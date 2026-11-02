import smtplib
import time

import streamlit as st

import auth_manager as auth
import maintenance_manager as mm


def _submit_login():
    username = st.session_state.get("sb_login_username", "")
    password = st.session_state.get("sb_login_password", "")
    user = auth.authenticate(username, password)
    st.session_state.pop("sb_login_password", None)
    if user:
        st.session_state["sb_authenticated_username"] = user["username"]
        st.session_state.pop("sb_login_error", None)
    else:
        st.session_state["sb_login_error"] = True


def _submit_recovery():
    expected_hash = st.session_state.get("sb_recovery_code_hash")
    active_username = st.session_state.get("sb_recovery_username_active")
    expires_at = st.session_state.get("sb_recovery_expires_at", 0)
    attempts = st.session_state.get("sb_recovery_attempts", 0)
    code = st.session_state.get("sb_recovery_code", "")
    new_password = st.session_state.get("sb_recovery_new_password", "")

    if not expected_hash or not active_username or time.time() > expires_at:
        st.session_state.pop("sb_recovery_code_hash", None)
        st.session_state["sb_recovery_result"] = (
            "warning",
            "El código no existe o venció. Solicitá uno nuevo.",
        )
    elif attempts >= 5:
        st.session_state.pop("sb_recovery_code_hash", None)
        st.session_state["sb_recovery_result"] = (
            "warning",
            "Se alcanzó el límite de intentos. Solicitá un código nuevo.",
        )
    elif not auth.verify_recovery_code(code, expected_hash):
        st.session_state["sb_recovery_attempts"] = attempts + 1
        st.session_state["sb_recovery_result"] = ("warning", "Código incorrecto.")
    else:
        try:
            auth.set_user_password(active_username, new_password, admin_only=True)
        except ValueError as exc:
            st.session_state["sb_recovery_result"] = ("warning", str(exc))
        except OSError as exc:
            st.session_state["sb_recovery_result"] = (
                "error",
                f"No se pudo guardar la contraseña: {exc}",
            )
        else:
            st.session_state.pop("sb_recovery_code_hash", None)
            st.session_state.pop("sb_recovery_username_active", None)
            st.session_state["sb_recovery_result"] = (
                "success",
                "Contraseña actualizada. Ya podés iniciar sesión.",
            )
    st.session_state.pop("sb_recovery_code", None)
    st.session_state.pop("sb_recovery_new_password", None)


def _submit_create_user():
    current_user = auth.get_active_user(
        st.session_state.get("sb_authenticated_username")
    )
    if not current_user or current_user["role"] != "administrador":
        st.session_state["sb_user_admin_result"] = (
            "error",
            "Se requiere una cuenta administradora para crear usuarios.",
        )
    else:
        username = st.session_state.get("sb_create_username", "")
        password = st.session_state.get("sb_create_password", "")
        role = st.session_state.get("sb_create_role", "")
        try:
            auth.create_user(username, password, role)
        except (ValueError, OSError) as exc:
            st.session_state["sb_user_admin_result"] = ("error", str(exc))
        else:
            st.session_state["sb_user_admin_result"] = (
                "success",
                f"Usuario '{username.strip().lower()}' creado.",
            )
    st.session_state.pop("sb_create_password", None)


def _render_recovery():
    with st.expander("🔐 Recuperar contraseña", expanded=False):
        username = st.text_input("Usuario administrador", key="sb_recovery_username")
        if st.button(
            "Enviar código al correo del administrador",
            key="sb_recovery_send_code",
            use_container_width=True,
        ):
            now = time.time()
            last_request = st.session_state.get("sb_recovery_last_request", 0)
            if now - last_request < 60:
                st.warning("Esperá un minuto antes de solicitar otro código.")
            else:
                st.session_state["sb_recovery_last_request"] = now
                st.session_state.pop("sb_recovery_code_hash", None)
                try:
                    code = auth.send_admin_recovery_code(username)
                except (OSError, ValueError, smtplib.SMTPException) as exc:
                    st.error(f"No se pudo enviar el correo. Revisá la configuración SMTP: {exc}")
                else:
                    if code:
                        st.session_state["sb_recovery_username_active"] = username.strip().lower()
                        st.session_state["sb_recovery_code_hash"] = auth.hash_recovery_code(code)
                        st.session_state["sb_recovery_expires_at"] = now + 600
                        st.session_state["sb_recovery_attempts"] = 0
                    st.info(
                        "Si el usuario corresponde a un administrador, se enviará "
                        "un código al correo configurado. Revisá también el correo no deseado."
                    )

        with st.form("sb_recovery_reset_form"):
            st.text_input(
                "Código recibido por correo", max_chars=6, key="sb_recovery_code"
            )
            st.text_input(
                "Nueva contraseña",
                type="password",
                key="sb_recovery_new_password",
                help="Usá al menos 12 caracteres.",
            )
            st.form_submit_button(
                "Restablecer contraseña",
                use_container_width=True,
                on_click=_submit_recovery,
            )
        result = st.session_state.pop("sb_recovery_result", None)
        if result:
            getattr(st, result[0])(result[1])


def _render_login():
    st.markdown(
        """
        <div class="admin-config-box">
            <div class="admin-config-header">Acceso a mantenimiento</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    with st.form("sb_login_form"):
        st.text_input("Usuario", key="sb_login_username")
        st.text_input("Contraseña", type="password", key="sb_login_password")
        st.form_submit_button(
            "Ingresar", use_container_width=True, on_click=_submit_login
        )
    if st.session_state.pop("sb_login_error", False):
        st.error("Usuario o contraseña incorrectos.")
    _render_recovery()


def _render_user_admin():
    with st.expander("👥 Administración de usuarios", expanded=False):
        with st.form("sb_create_user_form"):
            username = st.text_input("Nuevo usuario", key="sb_create_username")
            password = st.text_input(
                "Contraseña inicial",
                type="password",
                key="sb_create_password",
                help="Mínimo 12 caracteres.",
            )
            role = st.selectbox(
                "Rol", options=["operador", "administrador"], key="sb_create_role"
            )
            st.form_submit_button(
                "Crear usuario",
                use_container_width=True,
                on_click=_submit_create_user,
            )
        result = st.session_state.pop("sb_user_admin_result", None)
        if result:
            getattr(st, result[0])(result[1])

        users = auth.list_users()
        if users:
            st.markdown("**Usuarios registrados**")
            for user in users:
                st.caption(
                    f"{user['username']} · {user['role']} · "
                    f"{'activo' if user['active'] else 'inactivo'}"
                )


def _render_machine_service(machine_key, title, prefix, default_last, default_interval, admin):
    with st.expander(title, expanded=False):
        config = mm.get_machine_service_config(machine_key)
        last_hours = float(config.get("last_service_hours", default_last))
        interval = float(config.get("service_interval_hours", default_interval))

        if admin:
            new_last = st.number_input(
                "Último service (hs):",
                min_value=0.0,
                max_value=200000.0,
                value=last_hours,
                step=50.0,
                key=f"{prefix}_last",
            )
            new_interval = st.number_input(
                "Intervalo entre services (hs):",
                min_value=100.0,
                max_value=50000.0,
                value=interval,
                step=100.0,
                key=f"{prefix}_interval",
            )
            if st.button("💾 Guardar configuración", key=f"{prefix}_save"):
                if not auth.is_admin(st.session_state.get("sb_authenticated_username")):
                    st.error("Se requiere una cuenta administradora.")
                elif not mm.update_machine_service_config(
                    machine_key,
                    last_service_hours=new_last,
                    service_interval_hours=new_interval,
                ):
                    st.error("No se pudo guardar la configuración.")
                else:
                    st.success("Configuración guardada.")
                    st.rerun()
        else:
            st.caption(
                f"Último service: {last_hours:,.2f} hs · "
                f"Intervalo: {interval:,.2f} hs"
            )

        current_hours = st.number_input(
            "Horas actuales al realizar el service:",
            min_value=0.0,
            max_value=200000.0,
            value=last_hours,
            step=10.0,
            key=f"{prefix}_reset_hours",
        )
        if st.button("🔄 Registrar reset de service", key=f"{prefix}_reset"):
            current_user = auth.get_active_user(
                st.session_state.get("sb_authenticated_username")
            )
            if not current_user:
                st.error("La sesión venció. Ingresá nuevamente.")
                st.session_state.pop("sb_authenticated_username", None)
                st.rerun()
            elif not mm.reset_service_to_current_hours(
                machine_key=machine_key,
                current_hours=current_hours,
                notes=f"Service registrado por {current_user['username']}",
            ):
                st.error("No se pudo registrar el reset de service.")
            else:
                st.success("Service registrado correctamente.")
                st.rerun()


def render_sidebar():
    with st.sidebar:
        st.markdown("### 🛠️ Mantenimiento Preventivo")
        try:
            auth.initialize_bootstrap_admin()
        except (ValueError, OSError) as exc:
            st.error(f"No se pudo inicializar el administrador: {exc}")

        username = st.session_state.get("sb_authenticated_username")
        current_user = auth.get_active_user(username) if username else None
        if username and not current_user:
            st.session_state.pop("sb_authenticated_username", None)

        if not current_user:
            _render_login()
            return

        is_admin = current_user["role"] == "administrador"
        st.success(f"Sesión: {current_user['username']} ({current_user['role']})")
        if st.button("Cerrar sesión", key="sb_logout", use_container_width=True):
            st.session_state.pop("sb_authenticated_username", None)
            st.rerun()

        if is_admin:
            _render_user_admin()

        _render_machine_service(
            "SULLAIR_COMPRESSOR",
            "⚙️ Service Sullair",
            "sb_sullair",
            48002.0,
            3500.0,
            is_admin,
        )
        _render_machine_service(
            "AERCOM_22P",
            "⚙️ Service Aercom",
            "sb_aercom",
            10631.0,
            3000.0,
            is_admin,
        )
