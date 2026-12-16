import json
import re
from pathlib import Path
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]

EXCEL = ROOT / "backend/data/carga sep-dic 26 SE.xlsx"
OUTPUT = ROOT / "shared/academic-catalog.json"

# Nombre del programa y nivel académico.
# Las claves ambiguas se conservan sin inventar su nombre oficial.
PROGRAMS = {
    "ASyP": ("Agricultura Sustentable y Protegida", "TSU"),
    "IASyP": ("Agricultura Sustentable y Protegida", "ING"),
    "MERCA": ("Mercadotecnia", "TSU"),
    "LNM": ("Negocios y Mercadotecnia", "LIC"),
    "CADA": ("Clasificación Arancelaria y Despacho Aduanero", "TSU"),
    "LCIA": ("Comercio Internacional y Aduanas", "LIC"),
    "ILCG": ("Logística Comercial Global", "ING"),
    "MI": ("Mantenimiento Industrial", "TSU"),
    "IMI": ("Mantenimiento Industrial", "ING"),
    "LCS": ("Cadena de Suministro", "TSU"),
    "ILO": ("Logística", "ING"),
    "LDGRL": ("Diseño y Gestión de Redes Logísticas", "LIC"),
    "TAL": ("Tecnología de Alimentos", "TSU"),
    "IPAL": ("Procesos Alimentarios", "ING"),
    "SAUT": ("Sistemas Automotrices", "TSU"),
    "ISAUT": ("Sistemas Automotrices", "ING"),
    "IA": ("Inteligencia Artificial", "TSU"),
    "ITIID": ("Tecnologías de la Información e Innovación Digital", "ING"),
    "IDGS": ("Desarrollo y Gestión de Software", "ING"),
    "LE": ("Enfermería", "LIC"),
}

def clean(value):
    return " ".join(str(value or "").split())


def main():
    workbook = load_workbook(
        EXCEL,
        read_only=True,
        data_only=True,
    )

    catalog = {}
    total = 0

    for sheet in workbook:
        for row in sheet.iter_rows(
            min_row=2,
            values_only=True,
        ):
            period, code, group, subject = map(clean, row[:4])

            if not code or not group or not subject:
                continue

            match = re.fullmatch(r"(\d+)\s*([A-Z]+)", group.upper())

            if not match:
                raise ValueError(f"Grupo inválido: {group}")

            term = int(match.group(1))

            if code not in PROGRAMS:
                raise ValueError(f"Programa desconocido: {code}")

            name, level = PROGRAMS[code]

            program = catalog.setdefault(
                code,
                {
                    "code": code,
                    "name": name,
                    "level": level,
                    "terms": {},
                },
            )

            subjects = program["terms"].setdefault(str(term), [])

            if not any(
                item.casefold() == subject.casefold()
                for item in subjects
            ):
                subjects.append(subject)

            total += 1

    workbook.close()

    programs = sorted(
        catalog.values(),
        key=lambda item: (item["name"], item["code"]),
    )

    for program in programs:
        for subjects in program["terms"].values():
            subjects.sort(key=str.casefold)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    OUTPUT.write_text(
        json.dumps(
            programs,
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    print("Catálogo generado correctamente.")
    print(f"Programas educativos: {len(programs)}")
    print(f"Filas procesadas: {total}")
    print(f"Archivo: {OUTPUT}")

    print("\nProgramas con nivel pendiente de confirmar:")

    for program in programs:
        if program["level"] is None:
            print(program["code"], program["name"])


if __name__ == "__main__":
    main()