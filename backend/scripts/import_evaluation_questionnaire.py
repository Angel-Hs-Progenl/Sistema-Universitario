
import json
from pathlib import Path

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.core.database import engine
from app.modules.evaluacion_docente.models import Questionnaire
from app.modules.evaluacion_docente.router import QuestionnairePayload


ROOT = Path(__file__).resolve().parents[2]

FILE = ROOT / "shared" / "questionnaire-presencial.json"


def main():
    data = json.loads(FILE.read_text(encoding="utf-8-sig"))
    payload = QuestionnairePayload.model_validate(data)

    if len({q.id for q in payload.questions}) != len(payload.questions):
        raise ValueError("Hay identificadores duplicados.")

    if len({o.value for o in payload.options}) != len(payload.options):
        raise ValueError("Hay valores de escala duplicados.")

    if len({q.section for q in payload.questions}) != 3:
        raise ValueError("Se requieren exactamente tres secciones.")

    definition = payload.model_dump(exclude={"title"})

    with Session(engine) as db:
        existing = db.scalars(
            select(Questionnaire).where(
                Questionnaire.title == payload.title
            )
        ).all()

        for item in existing:
            if json.loads(item.definition) == definition:
                print("El cuestionario ya existe.")
                print("ID:", item.id)
                print("Version:", item.version)
                return

        version = (
            db.scalar(
                select(func.max(Questionnaire.version)).where(
                    Questionnaire.title == payload.title
                )
            ) or 0
        ) + 1

        questionnaire = Questionnaire(
            title=payload.title,
            version=version,
            definition=json.dumps(
                definition,
                ensure_ascii=False
            )
        )

        db.add(questionnaire)
        db.flush()

        questionnaire_id = questionnaire.id
        db.commit()

        print("Cuestionario importado correctamente.")
        print("ID:", questionnaire_id)
        print("Version:", version)
        print("Preguntas:", len(payload.questions))
        print("Opciones:", len(payload.options))


if __name__ == "__main__":
    main()
