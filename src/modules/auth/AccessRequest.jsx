import { useState } from "react";
import { Navigate } from "react-router-dom";
import { useAuth } from "../../app/Auth";
import { api, date } from "../../shared/api";
import { Alert, BusyButton, Field, useAsync } from "../../shared/ui";
import { ROLES } from "../../../shared/titulacion";
import "./access.css";

export default function AccessRequest() {
  const { user, loading: authLoading, error: authError, refresh } = useAuth();
  const state = useAsync(
    () => (user ? api("/auth/access-request") : Promise.resolve(null)),
    [user?.id],
  );
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setNotice("");
    state.setError("");
    try {
      const values = Object.fromEntries(new FormData(event.currentTarget));
      const result = await api("/auth/access-request", {
        method: "PUT",
        body: { ...values, version: state.data.version },
      });
      state.setData(result);
      setNotice(
        "Solicitud enviada. Administración revisará los datos y asignará el rol.",
      );
    } catch (error) {
      state.setError(error.message);
    } finally {
      setBusy(false);
    }
  }

  if (authLoading)
    return (
      <div className="page-loading" role="status">
        Comprobando acceso…
      </div>
    );
  if (authError) return <Alert>{authError}</Alert>;
  if (!user) return <Navigate to="/acceso" replace />;
  if (user.access_status === "approved") return <Navigate to="/" replace />;

  return (
    <div className="container access-request-page">
      <header className="access-intro">
        <span className="eyebrow">ACCESO AL PORTAL</span>
        <h1>Solicita tu acceso</h1>
        <p>
          Google verificó tu correo. Completa tus datos para que Administración
          compruebe tu vinculación y asigne el rol adecuado.
        </p>
      </header>
      <Alert>{state.error}</Alert>
      <Alert type="success">{notice}</Alert>
      {state.loading ? (
        <div className="page-loading" role="status">
          Cargando solicitud…
        </div>
      ) : state.data ? (
        <div className="access-request-grid">
          <section
            className="panel access-identity"
            aria-labelledby="identity-title"
          >
            <span className="eyebrow">IDENTIDAD VERIFICADA</span>
            <h2 id="identity-title">Cuenta de Google</h2>
            <dl>
              <div>
                <dt>Correo</dt>
                <dd>{state.data.email}</dd>
              </div>
              <div>
                <dt>Nombre de Google</dt>
                <dd>{state.data.google_name}</dd>
              </div>
              <div>
                <dt>Dominio</dt>
                <dd>{state.data.google_domain || "Excepción autorizada"}</dd>
              </div>
            </dl>
            <p>
              El rol solicitado es una referencia para revisión; solo
              Administración puede activarlo.
            </p>
          </section>
          <section
            className="panel access-form-panel"
            aria-labelledby="request-title"
          >
            <div className="access-form-heading">
              <div>
                <span className="eyebrow">SOLICITUD</span>
                <h2 id="request-title">Datos para revisión</h2>
              </div>
              <span className={`access-status ${state.data.status}`}>
                {state.data.status === "rejected"
                  ? "Requiere corrección"
                  : state.data.full_name
                    ? "En revisión"
                    : "Sin enviar"}
              </span>
            </div>
            {state.data.status === "rejected" && state.data.review_note && (
              <Alert>{state.data.review_note}</Alert>
            )}
            {state.data.full_name && state.data.status === "pending" && (
              <p className="access-submitted">
                Cuenta registrada el {date(state.data.created_at)} · solicitud
                en revisión
              </p>
            )}
            <form
              key={state.data.version}
              onSubmit={submit}
              className="access-form"
            >
              <Field
                name="full_name"
                label="Nombre completo"
                defaultValue={state.data.full_name || state.data.google_name}
                minLength={3}
                maxLength={150}
                required
              />
              <Field
                as="select"
                name="requested_role"
                label="Función que solicitas"
                defaultValue={state.data.requested_role || ""}
                required
              >
                <option value="" disabled>
                  Selecciona una función
                </option>
                {Object.entries(ROLES).map(([id, label]) => (
                  <option key={id} value={id}>
                    {label}
                  </option>
                ))}
              </Field>
              <Field
                name="affiliation"
                label="Carrera, área o dependencia"
                defaultValue={state.data.affiliation}
                minLength={3}
                maxLength={150}
                required
              />
              <Field
                name="identifier"
                label="Matrícula o identificador institucional"
                defaultValue={state.data.identifier}
                minLength={3}
                maxLength={40}
                required
              />
              <Field
                as="textarea"
                name="reason"
                label="Información adicional para la revisión (opcional)"
                defaultValue={state.data.reason}
                maxLength={500}
                rows={3}
              />
              <p className="access-form-help">
                Estos datos son declarados por ti; Administración debe
                verificarlos antes de aprobar.
              </p>
              <BusyButton
                className="button button-primary"
                busy={busy}
                busyText="Enviando…"
              >
                {state.data.full_name
                  ? "Actualizar solicitud"
                  : "Enviar solicitud"}
              </BusyButton>
            </form>
            <button
              type="button"
              className="button button-secondary"
              onClick={refresh}
            >
              Comprobar estado de acceso
            </button>
          </section>
        </div>
      ) : null}
    </div>
  );
}
