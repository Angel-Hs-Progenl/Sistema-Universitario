import { useState } from "react";
import {
  Check,
  RefreshCw,
  Search,
  ShieldCheck,
  UserRoundX,
} from "lucide-react";
import { api, date } from "../../shared/api";
import { Alert, BusyButton, Empty, Field, useAsync } from "../../shared/ui";
import { ROLES } from "../../../shared/titulacion";
import { useAuth } from "../../app/Auth";
import "./access.css";

const tabs = [
  ["pending", "Por revisar"],
  ["approved", "Habilitados"],
  ["rejected", "Devueltos"],
];

export default function AccessManagement() {
  const { user } = useAuth();
  const [status, setStatus] = useState("pending");
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const list = useAsync(
    () => api(`/admin/users?status=${status}&offset=${offset}`),
    [status, offset],
  );
  const detail = useAsync(
    () =>
      selectedId ? api(`/admin/users/${selectedId}`) : Promise.resolve(null),
    [selectedId],
  );
  const visible = (list.data?.items || []).filter((item) =>
    `${item.email} ${item.google_name} ${item.full_name} ${item.affiliation} ${item.identifier}`
      .toLocaleLowerCase("es-MX")
      .includes(query.toLocaleLowerCase("es-MX")),
  );

  async function decide(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const decision = event.nativeEvent.submitter?.value;
    const role = form.get("role") || null;
    if (decision === "approved" && !role) {
      setError("Selecciona el rol que recibirá la persona.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api(`/admin/users/${detail.data.id}/decision`, {
        method: "POST",
        body: {
          decision,
          role: decision === "approved" ? role : null,
          note: form.get("note"),
          version: detail.data.version,
        },
      });
      setNotice(
        decision === "approved"
          ? "Acceso aprobado. La persona deberá iniciar sesión de nuevo."
          : "Solicitud devuelta con una observación.",
      );
      setSelectedId(null);
      await list.refresh();
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(false);
    }
  }

  async function changeRole(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api(`/admin/users/${detail.data.id}/role`, {
        method: "POST",
        body: {
          role: form.get("role"),
          note: form.get("note"),
          version: detail.data.version,
        },
      });
      setNotice(
        "Rol actualizado. Las sesiones anteriores de esa cuenta se cerraron.",
      );
      await Promise.all([list.refresh(), detail.refresh()]);
    } catch (reason) {
      setError(reason.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="container access-admin-page">
      <header className="access-admin-heading">
        <div>
          <span className="eyebrow">ADMINISTRACIÓN DEL PORTAL</span>
          <h1>Acceso y roles</h1>
          <p>
            Comprueba los datos declarados junto con la identidad de Google
            antes de habilitar módulos.
          </p>
        </div>
        <button
          className="button button-secondary"
          onClick={() => {
            list.refresh();
            detail.refresh();
          }}
        >
          <RefreshCw size={16} /> Actualizar
        </button>
      </header>
      <Alert>{error || list.error || detail.error}</Alert>
      <Alert type="success">{notice}</Alert>
      <div
        className="access-admin-tabs"
        role="group"
        aria-label="Estado de cuentas"
      >
        {tabs.map(([value, label]) => (
          <button
            key={value}
            type="button"
            aria-pressed={status === value}
            onClick={() => {
              setStatus(value);
              setOffset(0);
              setSelectedId(null);
              setQuery("");
            }}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="access-admin-grid">
        <section className="panel access-admin-list" aria-label="Cuentas">
          <label className="access-search">
            <Search size={17} aria-hidden="true" />
            <span className="sr-only">Buscar en esta página</span>
            <input
              type="search"
              placeholder="Buscar en esta página"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <p className="access-result-count" role="status">
            {list.data?.total || 0} cuentas · mostrando {visible.length} en esta
            página
          </p>
          {list.loading ? (
            <p role="status">Cargando cuentas…</p>
          ) : visible.length ? (
            <ul className="access-user-list">
              {visible.map((item) => (
                <li key={item.id}>
                  <button
                    type="button"
                    className={selectedId === item.id ? "selected" : ""}
                    onClick={() => {
                      setSelectedId(item.id);
                      setError("");
                      setNotice("");
                    }}
                  >
                    <strong>{item.full_name || item.google_name}</strong>
                    <span>{item.email}</span>
                    <small>
                      {item.status === "approved"
                        ? ROLES[item.role]
                        : item.requested_role
                          ? `Solicita ${ROLES[item.requested_role]}`
                          : "Datos por completar"}
                    </small>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <Empty
              title={
                query
                  ? "Sin coincidencias en esta página"
                  : "Sin cuentas en este estado"
              }
            >
              Prueba otro estado o actualiza la lista.
            </Empty>
          )}
          <div className="access-pagination">
            <button
              type="button"
              className="button button-secondary small"
              disabled={offset === 0 || list.loading}
              onClick={() => {
                setOffset(Math.max(0, offset - 100));
                setSelectedId(null);
              }}
            >
              Anterior
            </button>
            <button
              type="button"
              className="button button-secondary small"
              disabled={list.loading || offset + 100 >= (list.data?.total || 0)}
              onClick={() => {
                setOffset(offset + 100);
                setSelectedId(null);
              }}
            >
              Siguiente
            </button>
          </div>
        </section>
        <section
          className="panel access-admin-detail"
          aria-label="Detalle de cuenta"
        >
          {detail.loading ? (
            <p role="status">Cargando detalle…</p>
          ) : detail.data ? (
            <>
              <div className="access-detail-heading">
                <span className="eyebrow">CUENTA SELECCIONADA</span>
                <h2>{detail.data.full_name || detail.data.google_name}</h2>
                <p>{detail.data.email}</p>
              </div>
              <dl className="access-facts">
                <div>
                  <dt>Google</dt>
                  <dd>
                    {detail.data.google_linked
                      ? `Vinculado · ${detail.data.google_domain || "excepción"}`
                      : "Sin vinculación"}
                  </dd>
                </div>
                <div>
                  <dt>Verificación</dt>
                  <dd>
                    {detail.data.google_verified_at
                      ? date(detail.data.google_verified_at)
                      : "No registrada"}
                  </dd>
                </div>
                <div>
                  <dt>Nombre declarado</dt>
                  <dd>{detail.data.full_name || "Pendiente"}</dd>
                </div>
                <div>
                  <dt>Función solicitada</dt>
                  <dd>{ROLES[detail.data.requested_role] || "Pendiente"}</dd>
                </div>
                <div>
                  <dt>Carrera, área o dependencia</dt>
                  <dd>{detail.data.affiliation || "Pendiente"}</dd>
                </div>
                <div>
                  <dt>Matrícula o identificador</dt>
                  <dd>{detail.data.identifier || "Pendiente"}</dd>
                </div>
                {Object.entries(detail.data.academic || {}).map(
                  ([key, value]) => (
                    <div key={key}>
                      <dt>
                        {key === "matricula"
                          ? "Matrícula de perfil"
                          : "Carrera de perfil"}
                      </dt>
                      <dd>{value}</dd>
                    </div>
                  ),
                )}
                <div>
                  <dt>Información adicional</dt>
                  <dd>{detail.data.reason || "Sin información adicional"}</dd>
                </div>
                <div>
                  <dt>Rol vigente</dt>
                  <dd>{ROLES[detail.data.role] || "Sin rol activo"}</dd>
                </div>
              </dl>
              {detail.data.review_note && (
                <p className="access-review-note">
                  Última observación: {detail.data.review_note}
                </p>
              )}
              {detail.data.status === "pending" && detail.data.full_name && (
                <form
                  key={detail.data.version}
                  onSubmit={decide}
                  className="access-decision"
                >
                  <h3>Resolver solicitud</h3>
                  <Field
                    as="select"
                    name="role"
                    label="Rol que se asignará al aprobar"
                    defaultValue=""
                  >
                    <option value="">Selecciona un rol</option>
                    {Object.entries(ROLES).map(([id, label]) => (
                      <option key={id} value={id}>
                        {label}
                      </option>
                    ))}
                  </Field>
                  <Field
                    as="textarea"
                    name="note"
                    label="Motivo del dictamen"
                    minLength={5}
                    maxLength={500}
                    rows={3}
                    required
                  />
                  <div className="access-decision-actions">
                    <BusyButton
                      className="button button-primary"
                      busy={busy}
                      type="submit"
                      name="decision"
                      value="approved"
                    >
                      <Check size={16} /> Aprobar y asignar rol
                    </BusyButton>
                    <BusyButton
                      className="button button-secondary"
                      busy={busy}
                      type="submit"
                      name="decision"
                      value="rejected"
                    >
                      <UserRoundX size={16} /> Devolver solicitud
                    </BusyButton>
                  </div>
                </form>
              )}
              {detail.data.status === "pending" && !detail.data.full_name && (
                <p className="access-review-note">
                  La persona aún debe completar sus datos antes del dictamen.
                </p>
              )}
              {detail.data.status === "approved" &&
                detail.data.id !== user.id && (
                  <form
                    key={detail.data.version}
                    onSubmit={changeRole}
                    className="access-decision"
                  >
                    <h3>Modificar rol vigente</h3>
                    <Field
                      as="select"
                      name="role"
                      label="Nuevo rol"
                      defaultValue={detail.data.role}
                      required
                    >
                      {Object.entries(ROLES).map(([id, label]) => (
                        <option key={id} value={id}>
                          {label}
                        </option>
                      ))}
                    </Field>
                    <Field
                      as="textarea"
                      name="note"
                      label="Motivo del cambio"
                      minLength={5}
                      maxLength={500}
                      rows={3}
                      required
                    />
                    <BusyButton className="button button-secondary" busy={busy}>
                      <ShieldCheck size={16} /> Guardar rol
                    </BusyButton>
                  </form>
                )}
              <div className="access-history">
                <h3>Actividad de la cuenta</h3>
                {detail.data.events?.length ? (
                  <ol>
                    {detail.data.events.map((event, index) => (
                      <li key={`${event.created_at}-${index}`}>
                        <span>{event.action}</span>
                        <time>{date(event.created_at)}</time>
                      </li>
                    ))}
                  </ol>
                ) : (
                  <p>Sin movimientos registrados.</p>
                )}
              </div>
            </>
          ) : (
            <div className="access-detail-empty">
              <ShieldCheck size={34} />
              <h2>Selecciona una cuenta</h2>
              <p>
                El detalle muestra la verificación de Google, los datos
                declarados y la actividad antes de asignar un rol.
              </p>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
