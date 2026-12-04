import test from "node:test";
import assert from "node:assert/strict";
import { DOCUMENTS } from "../shared/titulacion.js";
import { studentProgress } from "../shared/titulacion-progress.js";

const docs = (status) =>
  DOCUMENTS.filter((doc) => doc.required).map((doc) => ({
    kind: doc.id,
    status,
  }));
const application = (overrides = {}) => ({
  status: "revision",
  clearance: false,
  documents: docs("recibido"),
  events: [],
  ...overrides,
});

test("Adjuntar todos los archivos no se presenta como expediente validado", () => {
  const result = studentProgress(application());
  assert.equal(result.percent, 0);
  assert.equal(result.complete, false);
  assert.equal(result.pending.length, 7);
});
test("El 100 % exige documentos, Vinculación y validación final de Escolares", () => {
  const reviewed = application({
    documents: docs("validado"),
    clearance: true,
  });
  assert.equal(studentProgress(reviewed).percent, 88);
  assert.equal(studentProgress(reviewed).schoolApproved, false);
  const complete = studentProgress({ ...reviewed, status: "validada" });
  assert.equal(complete.percent, 100);
  assert.equal(complete.checks, 9);
  assert.equal(complete.complete, true);
  assert.equal(complete.phase, 2);
  assert.match(complete.description, /continuará/);
});
test("Validar siete documentos no oculta una liberación pendiente", () => {
  const result = studentProgress(application({ documents: docs("validado") }));
  assert.equal(result.validated, 7);
  assert.equal(result.complete, false);
  assert.equal(result.percent, 77);
});
test("Los documentos opcionales no suben ni bloquean el porcentaje", () => {
  for (const status of ["recibido", "rechazado", "validado"]) {
    const result = studentProgress(
      application({
        status: "validada",
        clearance: true,
        documents: [...docs("validado"), { kind: "foto", status }],
      }),
    );
    assert.equal(result.percent, 100);
    assert.equal(result.totalDocuments, 7);
  }
});
test("Una corrección identifica documento, área y observación sin perder validaciones", () => {
  const documents = docs("validado");
  documents.find((doc) => doc.kind === "pago").status = "rechazado";
  documents.find((doc) => doc.kind === "pago").note = "PDF de prueba ilegible";
  const result = studentProgress(
    application({ status: "rechazada", documents }),
  );
  assert.equal(result.editable, true);
  assert.equal(result.validated, 6);
  assert.equal(result.pending[0].area, "tesoreria");
  assert.equal(result.pending[0].note, "PDF de prueba ilegible");
  assert.match(result.description, /vuelve a enviar/);
});
test("Título disponible y entrega registrada son resultados distintos", () => {
  const available = studentProgress(
    application({
      status: "disponible",
      clearance: true,
      documents: docs("validado"),
    }),
  );
  const closed = studentProgress(
    application({
      status: "concluido",
      clearance: true,
      documents: docs("validado"),
    }),
  );
  assert.match(available.title, /disponible/);
  assert.match(closed.title, /concluyó/);
  assert.equal(available.complete, true);
  assert.equal(closed.complete, true);
});
test("Un estado adelantado sin evidencia no se presenta como 100 %", () => {
  const result = studentProgress(application({ status: "concluido" }));
  assert.notEqual(result.percent, 100);
  assert.equal(result.complete, false);
  assert.match(result.title, /por confirmar/);
});
test("La cancelación detiene la secuencia y conserva el acceso al motivo", () => {
  const result = studentProgress(application({ status: "cancelado" }));
  assert.equal(result.cancelled, true);
  assert.equal(result.phase, null);
  assert.match(result.description, /motivo/);
});
test("La fecha del dictamen no se sustituye por una carga o cambio ajeno", () => {
  const review = {
    action: "Documento validado",
    created_at: "2026-12-03T12:00:00Z",
  };
  const result = studentProgress(
    application({
      events: [
        { action: "Documento recibido", created_at: "2026-12-03T13:00:00Z" },
        review,
      ],
    }),
  );
  assert.equal(result.latestReview, review);
});
