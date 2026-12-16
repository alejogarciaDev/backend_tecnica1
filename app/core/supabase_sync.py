import os
import json
import logging
import urllib.request
import urllib.parse
import urllib.error
from typing import Optional, List, Dict, Any

logger = logging.getLogger("supabase_sync")

SUPABASE_URL = os.getenv("SUPABASE_URL", "https://ajqcibpkafteyckevkbu.supabase.co").rstrip("/")
SUPABASE_KEY = os.getenv(
    "SUPABASE_SERVICE_ROLE_KEY",
    os.getenv(
        "SUPABASE_KEY",
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImFqcWNpYnBrYWZ0ZXlja2V2a2J1Iiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc4MTcwOTUyOCwiZXhwIjoyMDk3Mjg1NTI4fQ.eJpUsudaoJwRADKHSKpoV1G2-qNt9HzLpHSA-W8OnHo",
    ),
)

_CACHED_SUPABASE_SCHOOL_ID: Optional[int] = None


def _send_request(
    url: str,
    method: str,
    data: Optional[dict] = None,
    extra_headers: Optional[Dict[str, str]] = None,
) -> Any:
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)
    encoded_data = json.dumps(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=encoded_data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=12) as response:
            res_data = response.read().decode("utf-8")
            return json.loads(res_data) if res_data else {}
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="ignore")
        logger.error(f"Supabase HTTP Error {e.code} on {method} {url}: {err_body}")
        raise Exception(f"Error de Supabase ({e.code}): {err_body}")
    except Exception as e:
        logger.error(f"Supabase request failed on {method} {url}: {e}")
        raise e


def resolve_supabase_school_id(explicit_school_id: Optional[int] = None) -> int:
    """
    Resuelve el ID de la escuela en la tabla centralizada `public.schools` de Supabase.
    Permite conectar multiples colegios independientes:
    - Si SUPABASE_SCHOOL_ID esta configurado en el entorno, usa ese ID.
    - Si no, busca en Supabase por SCHOOL_DOMAIN o SCHOOL_API_URL (o por la config YAML).
    - Si el colegio aun no existe en `public.schools`, lo registra automaticamente.
    """
    global _CACHED_SUPABASE_SCHOOL_ID
    if explicit_school_id is not None:
        return int(explicit_school_id)

    env_id = os.getenv("SUPABASE_SCHOOL_ID", "").strip()
    if env_id.isdigit():
        _CACHED_SUPABASE_SCHOOL_ID = int(env_id)
        return _CACHED_SUPABASE_SCHOOL_ID

    if _CACHED_SUPABASE_SCHOOL_ID is not None:
        return _CACHED_SUPABASE_SCHOOL_ID

    try:
        from app.core.school_config import get_school_config
        cfg = get_school_config()
        school_name = os.getenv("SCHOOL_NAME") or getattr(cfg, "name", 'E.E.S.T. N° 1 "Nuestra Señora del Valle" - Muñiz')
        school_domain = os.getenv("SCHOOL_DOMAIN") or getattr(cfg, "domain", "tecnican1muñiz.com")
        school_api_url = os.getenv("SCHOOL_API_URL") or "https://api.xn--tecnican1muiz-skb.com"
        primary_color = getattr(cfg, "primary_color", "#DC2626")
        secondary_color = getattr(cfg, "secondary_color", "#EF4444")
        modules = getattr(cfg, "modules", None) or {"panol": True, "campus": True, "alumnos": True}
    except Exception:
        school_name = os.getenv("SCHOOL_NAME", 'E.E.S.T. N° 1 "Nuestra Señora del Valle" - Muñiz')
        school_domain = os.getenv("SCHOOL_DOMAIN", "tecnican1muñiz.com")
        school_api_url = os.getenv("SCHOOL_API_URL", "https://api.xn--tecnican1muiz-skb.com")
        primary_color = "#DC2626"
        secondary_color = "#EF4444"
        modules = {"panol": True, "campus": True, "alumnos": True}

    # Si es el colegio base local por defecto sin dominio real, usar tecnican1muñiz.com
    if school_domain in ("colegio.local", "", None):
        school_domain = "tecnican1muñiz.com"

    try:
        q_domain = urllib.parse.quote(school_domain)
        res = _send_request(f"{SUPABASE_URL}/rest/v1/schools?domain=eq.{q_domain}&select=id", "GET")
        if isinstance(res, list) and len(res) > 0:
            _CACHED_SUPABASE_SCHOOL_ID = int(res[0]["id"])
            return _CACHED_SUPABASE_SCHOOL_ID

        q_api = urllib.parse.quote(school_api_url)
        res_api = _send_request(f"{SUPABASE_URL}/rest/v1/schools?api_url=eq.{q_api}&select=id", "GET")
        if isinstance(res_api, list) and len(res_api) > 0:
            _CACHED_SUPABASE_SCHOOL_ID = int(res_api[0]["id"])
            return _CACHED_SUPABASE_SCHOOL_ID

        # Crear la escuela en Supabase si es un colegio nuevo
        created = _send_request(
            f"{SUPABASE_URL}/rest/v1/schools",
            "POST",
            {
                "name": school_name,
                "domain": school_domain,
                "api_url": school_api_url,
                "primary_color": primary_color,
                "secondary_color": secondary_color,
                "modules": modules,
                "school_type": "Tecnica",
                "is_active": True,
            },
            extra_headers={"Prefer": "return=representation"},
        )
        if isinstance(created, list) and len(created) > 0:
            _CACHED_SUPABASE_SCHOOL_ID = int(created[0]["id"])
            return _CACHED_SUPABASE_SCHOOL_ID
    except Exception as e:
        logger.warning(f"No se pudo resolver school_id en Supabase, usando fallback 3: {e}")

    return 3


def _find_auth_user_by_email(email: str) -> Optional[str]:
    email_lower = (email or "").strip().lower()
    if not email_lower:
        return None
    try:
        page = 1
        while page <= 5:
            users_list = _send_request(f"{SUPABASE_URL}/auth/v1/admin/users?page={page}&per_page=200", "GET")
            users = users_list.get("users", []) if isinstance(users_list, dict) else []
            for u in users:
                if (u.get("email") or "").strip().lower() == email_lower:
                    return u.get("id")
            if len(users) < 200:
                break
            page += 1
    except Exception as e:
        logger.error(f"Error buscando usuario en Supabase Auth ({email_lower}): {e}")
    return None


def _upsert_profile_and_role_table(
    supabase_uid: str,
    email: str,
    password: Optional[str],
    name: Optional[str],
    school_id: int,
    role: str,
    dni: Optional[str] = None,
    dashboards: Optional[List[str]] = None,
    extra_alumno: Optional[dict] = None,
) -> None:
    role_clean = (role or "alumno").lower().strip()
    full_name = (name or email.split("@")[0]).strip()
    email_clean = email.strip().lower()
    dni_clean = str(dni).strip() if dni else ""

    # 1. Upsert en public.profiles
    profile_payload = {
        "id": supabase_uid,
        "name": full_name,
        "role": role_clean,
        "school_id": school_id,
        "correo_electronico": email_clean,
        "dni": dni_clean or None,
    }
    if password is not None:
        profile_payload["contrasena"] = password

    try:
        _send_request(
            f"{SUPABASE_URL}/rest/v1/profiles?on_conflict=id",
            "POST",
            profile_payload,
            extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
        )
    except Exception as e:
        logger.error(f"Error upsert en public.profiles ({email_clean}): {e}")

    # 2. Upsert en tabla especifica: public.alumnos vs public.personal_institucional
    if role_clean == "alumno":
        parts = full_name.split(" ", 1)
        nombre_val = (extra_alumno or {}).get("nombre") or parts[0]
        apellido_val = (extra_alumno or {}).get("apellido") or (parts[1] if len(parts) > 1 else "Estudiante")
        alumno_payload = {
            "escuela_id": school_id,
            "nombre_completo": nombre_val,
            "apellido": apellido_val,
            "dni": dni_clean or f"SIN-DNI-{supabase_uid[:8]}",
            "correo_electronico": email_clean,
            "activo": True,
        }
        if password is not None:
            alumno_payload["contrasena"] = password
        if extra_alumno:
            if extra_alumno.get("legajo") is not None:
                alumno_payload["legajo"] = extra_alumno["legajo"]
            if extra_alumno.get("curso_division") is not None:
                alumno_payload["curso_division"] = extra_alumno["curso_division"]
            if extra_alumno.get("estado_academico") is not None:
                alumno_payload["estado_academico"] = extra_alumno["estado_academico"]

        try:
            _send_request(
                f"{SUPABASE_URL}/rest/v1/alumnos?on_conflict=correo_electronico",
                "POST",
                alumno_payload,
                extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
            )
        except Exception as e:
            logger.error(f"Error upsert en public.alumnos ({email_clean}): {e}")
    else:
        personal_payload = {
            "escuela_id": school_id,
            "dni": dni_clean or None,
            "nombre_completo": full_name,
            "correo_electronico": email_clean,
            "rol_principal": role_clean,
            "dashboards": dashboards if dashboards is not None else [],
            "activo": True,
        }
        if password is not None:
            personal_payload["contrasena"] = password

        try:
            _send_request(
                f"{SUPABASE_URL}/rest/v1/personal_institucional?on_conflict=correo_electronico,escuela_id",
                "POST",
                personal_payload,
                extra_headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
            )
        except Exception as e:
            logger.error(f"Error upsert en public.personal_institucional ({email_clean}): {e}")


def create_supabase_user(
    email: str,
    password: str,
    name: Optional[str] = None,
    school_id: Optional[int] = None,
    role: str = "alumno",
    dni: Optional[str] = None,
    dashboards: Optional[List[str]] = None,
    extra_alumno: Optional[dict] = None,
) -> str:
    """
    Crea (o actualiza) el usuario en Supabase Auth y sincroniza su perfil en
    `public.profiles` y en `public.alumnos` / `public.personal_institucional`
    asociado a su `school_id`.
    """
    sid = resolve_supabase_school_id(school_id)
    email_clean = email.strip().lower()
    role_clean = (role or "alumno").lower().strip()

    auth_url = f"{SUPABASE_URL}/auth/v1/admin/users"
    auth_data = {
        "email": email_clean,
        "password": password,
        "email_confirm": True,
        "app_metadata": {"school_id": sid, "role": role_clean},
        "user_metadata": {"name": name or email_clean.split("@")[0]},
    }

    supabase_uid = None
    try:
        auth_res = _send_request(auth_url, "POST", auth_data)
        supabase_uid = auth_res.get("id")
    except Exception as e:
        logger.info(f"Usuario Auth ya existente o fallo POST ({email_clean}), buscando existente: {e}")
        supabase_uid = _find_auth_user_by_email(email_clean)
        if supabase_uid:
            _send_request(
                f"{auth_url}/{supabase_uid}",
                "PUT",
                {
                    "password": password,
                    "app_metadata": {"school_id": sid, "role": role_clean},
                    "user_metadata": {"name": name or email_clean.split("@")[0]},
                },
            )
        else:
            raise e

    if not supabase_uid:
        raise Exception("No se pudo obtener el UUID del usuario en Supabase Auth")

    _upsert_profile_and_role_table(
        supabase_uid=supabase_uid,
        email=email_clean,
        password=password,
        name=name,
        school_id=sid,
        role=role_clean,
        dni=dni,
        dashboards=dashboards,
        extra_alumno=extra_alumno,
    )

    return supabase_uid


def update_supabase_user(
    supabase_uid: Optional[str] = None,
    email: Optional[str] = None,
    password: Optional[str] = None,
    name: Optional[str] = None,
    role: Optional[str] = None,
    dni: Optional[str] = None,
    dashboards: Optional[List[str]] = None,
    school_id: Optional[int] = None,
    old_email: Optional[str] = None,
) -> Optional[str]:
    """
    Actualiza un usuario en Supabase Auth y sus tablas asociadas (`profiles`,
    `alumnos` / `personal_institucional`).
    """
    sid = resolve_supabase_school_id(school_id)
    uid = supabase_uid or _find_auth_user_by_email(old_email or email or "")
    if not uid:
        return None

    auth_data: Dict[str, Any] = {}
    if email is not None:
        auth_data["email"] = email.strip().lower()
        auth_data["email_confirm"] = True
    if password is not None and password.strip():
        auth_data["password"] = password.strip()
    if role is not None:
        auth_data["app_metadata"] = {"school_id": sid, "role": role.lower().strip()}
    if name is not None:
        auth_data["user_metadata"] = {"name": name}

    if auth_data:
        _send_request(f"{SUPABASE_URL}/auth/v1/admin/users/{uid}", "PUT", auth_data)

    target_email = (email or old_email or "").strip().lower()
    if target_email and role:
        _upsert_profile_and_role_table(
            supabase_uid=uid,
            email=target_email,
            password=password.strip() if (password and password.strip()) else None,
            name=name,
            school_id=sid,
            role=role,
            dni=dni,
            dashboards=dashboards,
        )

    return uid


def delete_supabase_user(
    supabase_uid: Optional[str] = None,
    email: Optional[str] = None,
    school_id: Optional[int] = None,
) -> None:
    """
    Elimina un usuario de Supabase Auth (cascade en profiles) y limpia su
    registro en `alumnos` y `personal_institucional`.
    """
    sid = resolve_supabase_school_id(school_id)
    uid = supabase_uid or (_find_auth_user_by_email(email) if email else None)

    if uid:
        try:
            _send_request(f"{SUPABASE_URL}/auth/v1/admin/users/{uid}", "DELETE")
        except Exception as e:
            logger.error(f"Error al eliminar usuario en Supabase Auth ({uid}): {e}")

    if email:
        q_email = urllib.parse.quote(email.strip().lower())
        try:
            _send_request(f"{SUPABASE_URL}/rest/v1/alumnos?correo_electronico=eq.{q_email}&escuela_id=eq.{sid}", "DELETE")
        except Exception as e:
            logger.error(f"Error al eliminar de public.alumnos: {e}")
        try:
            _send_request(f"{SUPABASE_URL}/rest/v1/personal_institucional?correo_electronico=eq.{q_email}&escuela_id=eq.{sid}", "DELETE")
        except Exception as e:
            logger.error(f"Error al eliminar de public.personal_institucional: {e}")


def sync_all_users_to_supabase(db) -> Dict[str, Any]:
    """
    Sincroniza todos los usuarios locales de la base PostgreSQL de esta escuela
    con el proyecto central de Supabase bajo su `school_id`.
    """
    from app.modules.users.users.models import User
    from app.modules.academico.alumnos.models import Alumno

    sid = resolve_supabase_school_id()
    users = db.query(User).all()
    synced = 0
    errors = []

    for u in users:
        try:
            role_name = u.role.name if u.role else "alumno"
            dashboards = [
                p.name.split(":", 1)[1]
                for p in (u.permissions or [])
                if p.name and p.name.startswith("dashboard:")
            ]

            extra_alumno = None
            if role_name == "alumno":
                alum = db.query(Alumno).filter(Alumno.user_id == u.id).first()
                if alum:
                    curso_div = ""
                    if getattr(alum, "curso", None):
                        curso_div = f"{alum.curso.anio}° {alum.curso.division}".strip()
                    extra_alumno = {
                        "nombre": alum.nombre,
                        "apellido": alum.apellido,
                        "legajo": getattr(alum, "legajo", None),
                        "curso_division": curso_div or None,
                        "estado_academico": getattr(alum, "estado", "Activo"),
                    }

            if u.supabase_uid:
                _upsert_profile_and_role_table(
                    supabase_uid=u.supabase_uid,
                    email=u.email,
                    password=None,
                    name=u.name,
                    school_id=sid,
                    role=role_name,
                    dni=u.dni,
                    dashboards=dashboards,
                    extra_alumno=extra_alumno,
                )
            else:
                uid = _find_auth_user_by_email(u.email)
                if uid:
                    u.supabase_uid = uid
                    _upsert_profile_and_role_table(
                        supabase_uid=uid,
                        email=u.email,
                        password=None,
                        name=u.name,
                        school_id=sid,
                        role=role_name,
                        dni=u.dni,
                        dashboards=dashboards,
                        extra_alumno=extra_alumno,
                    )
                else:
                    # Si no tiene Auth en Supabase aun, usar su DNI como clave inicial por defecto en Auth
                    init_pwd = str(u.dni).strip() if u.dni else "123456"
                    uid = create_supabase_user(
                        email=u.email,
                        password=init_pwd,
                        name=u.name,
                        school_id=sid,
                        role=role_name,
                        dni=u.dni,
                        dashboards=dashboards,
                        extra_alumno=extra_alumno,
                    )
                    u.supabase_uid = uid
            synced += 1
        except Exception as e:
            errors.append({"email": u.email, "error": str(e)})

    try:
        db.commit()
    except Exception:
        db.rollback()

    return {"school_id": sid, "total": len(users), "synced": synced, "errors": errors}
