import { Link } from "react-router-dom";
import { ArrowRight, CircleCheck, Clock3 } from "lucide-react";
import { studentProgress } from "../../../../shared/titulacion-progress";
import { date } from "../../../shared/api";

const areas = { escolares: "Servicios Escolares", tesoreria: "Tesorería" };
const statusText = {
  recibido: "Pendiente de revisión",
  pendiente: "Sin archivo",
  rechazado: "Con observación",
};

export default function StudentProgress({ app }) {
  const progress = studentProgress(app);
  return (
    <section
      className={`student-progress ${progress.complete ? "is-complete" : ""}`}
      aria-labelledby="student-progress-title"
    >
      <div className="student-progress-heading">
        <div>
          <span className="overline">SEGUIMIENTO DE TITULACIÓN</span>
          <h2 id="student-progress-title">{progress.title}</h2>
          <p>{progress.description}</p>
        </div>
        {!progress.cancelled && (
          <div className="student-progress-value">
            <strong>
              {progress.percent}
              <span> %</span>
            </strong>
            <span>del expediente validado</span>
          </div>
        )}
      </div>
      {!progress.cancelled && (
        <>
          <progress
            value={progress.checks}
            max={progress.total}
            aria-label="Comprobaciones de revisión del expediente"
            aria-valuetext={`${progress.checks} de ${progress.total} comprobaciones registradas; ${progress.percent} por ciento. No representa la entrega del título.`}
          />
          <p className="student-progress-explanation">
            {progress.complete
              ? "Expediente validado al 100 %. La gestión y entrega del título se muestran por separado abajo."
              : `${progress.checks} de ${progress.total} comprobaciones: ${progress.totalDocuments} documentos, Vinculación y validación final de Escolares. Adjuntar un archivo no lo valida.`}
          </p>
          <dl className="student-review-areas">
            <div>
              <dt>Documentos</dt>
              <dd>
                {progress.validated} de {progress.totalDocuments} validados
              </dd>
            </div>
            <div>
              <dt>Vinculación</dt>
              <dd>
                {app.clearance ? (
                  <CircleCheck size={16} aria-hidden="true" />
                ) : (
                  <Clock3 size={16} aria-hidden="true" />
                )}
                {app.clearance ? "Liberada" : "Pendiente"}
              </dd>
            </div>
            <div>
              <dt>Validación final de Escolares</dt>
              <dd>{progress.schoolApproved ? "Registrada" : "Pendiente"}</dd>
            </div>
          </dl>
          {app.clearance_note && (
            <p className="doc-note">Vinculación: {app.clearance_note}</p>
          )}
          {!progress.complete && progress.pending.length > 0 && (
            <details
              className="student-review-pending"
              open={progress.editable}
            >
              <summary>
                {progress.editable
                  ? "Documentos por completar o revisar"
                  : "Qué falta por validar"}{" "}
                · {progress.pending.length}
              </summary>
              <ul>
                {progress.pending.map((doc) => (
                  <li key={doc.id}>
                    <div>
                      <strong>{doc.name}</strong>
                      <span>
                        {statusText[doc.status]} · {areas[doc.area]}
                      </span>
                    </div>
                    {doc.note && <p>Observación: {doc.note}</p>}
                  </li>
                ))}
              </ul>
            </details>
          )}
          {!progress.complete &&
            app.status === "revision" &&
            progress.rows.some((doc) => doc.status === "rechazado") && (
              <p>
                Hay observaciones registradas. Escolares debe habilitar la
                corrección antes de que puedas reemplazar archivos.
              </p>
            )}
          <ol
            className="student-process-stages"
            aria-label="Etapas del trámite"
          >
            {[
              "Preparación",
              "Revisión del expediente",
              "Gestión del título",
              "Entrega",
            ].map((label, index) => (
              <li
                key={label}
                aria-current={index === progress.phase ? "step" : undefined}
              >
                <span aria-hidden="true">
                  {index < progress.phase || app.status === "concluido" ? (
                    <CircleCheck size={16} />
                  ) : (
                    String(index + 1).padStart(2, "0")
                  )}
                </span>
                <div>
                  {label}
                  <small>
                    {index === progress.phase
                      ? app.status === "concluido"
                        ? "Entrega registrada"
                        : "Etapa actual"
                      : index < progress.phase
                        ? "Completada"
                        : "Pendiente"}
                  </small>
                </div>
              </li>
            ))}
          </ol>
        </>
      )}
      {app.delivery && (
        <div className="student-delivery">
          <strong>Indicaciones de entrega</strong>
          <p>{app.delivery}</p>
        </div>
      )}
      <div className="student-progress-links">
        {progress.editable && (
          <Link className="button button-primary" to="/titulacion/documentos">
            Revisar documentos <ArrowRight size={15} />
          </Link>
        )}
        <Link className="text-link" to="/titulacion/seguimiento">
          {progress.cancelled
            ? "Consultar motivo de cancelación"
            : "Ver historial y observaciones"}{" "}
          <ArrowRight size={14} />
        </Link>
        <span>
          {progress.latestReview
            ? `Último dictamen: ${date(progress.latestReview.created_at, true)}`
            : "Aún no hay dictámenes registrados."}
        </span>
      </div>
    </section>
  );
}
