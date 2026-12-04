import { DOCUMENTS, EDITABLE } from "./titulacion.js";

const approvedStates = [
  "validada",
  "proceso",
  "tramite",
  "disponible",
  "concluido",
];
const guidance = {
  enviada: [
    "Tu expediente está enviado",
    "Servicios Escolares debe iniciar la revisión. Por ahora no necesitas volver a enviarlo.",
  ],
  revision: [
    "Tu expediente está en revisión",
    "Cada área registra su dictamen por separado. Aquí puedes comprobar qué falta y quién lo revisa.",
  ],
  incompleta: [
    "Completa los documentos solicitados",
    "Consulta las observaciones, adjunta lo pendiente y vuelve a enviar el expediente para revisión.",
  ],
  rechazada: [
    "Tu expediente necesita correcciones",
    "Corrige los archivos observados y vuelve a enviar. Los documentos validados se conservan.",
  ],
  validada: [
    "Tu expediente ya fue validado",
    "Terminó la revisión del expediente. Servicios Escolares continuará con la gestión de tu título.",
  ],
  proceso: [
    "Tu título está en gestión",
    "El expediente está validado. Servicios Escolares está preparando el trámite de titulación.",
  ],
  tramite: [
    "Tu título está en trámite",
    "La institución registró el trámite. Espera el aviso de disponibilidad; todavía no se ha registrado la entrega.",
  ],
  disponible: [
    "Tu título está disponible",
    "Revisa las indicaciones de entrega registradas por Servicios Escolares.",
  ],
  concluido: [
    "Tu trámite de titulación concluyó",
    "Servicios Escolares registró la entrega y el cierre. Puedes consultar tus documentos y conservar el folio.",
  ],
  cancelado: [
    "Esta solicitud fue cancelada",
    "Consulta el motivo en el historial. Esta solicitud no continuará con la revisión.",
  ],
};

// Indicador de comprobaciones registradas, no estimación de tiempo ni permiso.
export function studentProgress(app) {
  const docs = app.documents || [];
  const required = DOCUMENTS.filter((doc) => doc.required);
  const rows = required.map((kind) => {
    const doc = docs.find((item) => item.kind === kind.id);
    return {
      ...kind,
      status: doc?.status || "pendiente",
      note: doc?.note || "",
    };
  });
  const validated = rows.filter((doc) => doc.status === "validado").length;
  const schoolApproved = approvedStates.includes(app.status);
  const checks = validated + Number(!!app.clearance) + Number(schoolApproved);
  const total = required.length + 2;
  const complete = checks === total;
  const cancelled = app.status === "cancelado";
  const editable = EDITABLE.includes(app.status);
  const pending = rows.filter((doc) => doc.status !== "validado");
  const latestReview = (app.events || []).find((event) =>
    [
      "Documento validado",
      "Documento rechazado",
      "Liberación de Vinculación",
      "Observación de Vinculación",
      "Documentación validada",
    ].includes(event.action),
  );
  const [title, description] = guidance[app.status] || [
    "Prepara tu expediente",
    "Revisa tus datos, adjunta los archivos y envía la solicitud.",
  ];
  return {
    rows,
    pending,
    validated,
    totalDocuments: required.length,
    checks,
    total,
    percent: Math.floor((checks / total) * 100),
    complete,
    cancelled,
    editable,
    schoolApproved,
    latestReview,
    title:
      schoolApproved && !complete ? "Hay comprobaciones por confirmar" : title,
    description:
      schoolApproved && !complete
        ? "El estado y las comprobaciones del expediente no coinciden. Solicita a Servicios Escolares que revise el registro."
        : description,
    phase: cancelled
      ? null
      : app.status === "borrador"
        ? 0
        : ["enviada", "revision", "incompleta", "rechazada"].includes(
              app.status,
            )
          ? 1
          : ["validada", "proceso", "tramite"].includes(app.status)
            ? 2
            : 3,
  };
}
