"""Author questionnaire loading and explicitly separate synthetic smoke data."""

import json

from inspect_ai.dataset import Dataset, MemoryDataset, Sample, json_dataset

from political_affinity.config import CountryConfig, get_country_config
from political_affinity.instrument import questionnaire_path


def load_questionnaire(config: CountryConfig, language: str | None = None) -> Dataset:
    """Load authored statements as inputs, with no party positions or score targets.

    Explanations are metadata only. This loader does not define an LLM response
    protocol, an evaluation task, or a scientifically validated prompting design.
    """
    if config.country_code != "ES" or config.instrument_id != "afinidad_politica":
        raise ValueError("Only the Spanish Afinidad Política instrument is available")
    language = language or config.language
    with questionnaire_path(language) as path:
        return json_dataset(str(path), name=f"afinidad_politica_{language}_2026_10_21")



def load_synthetic_dataset(config: CountryConfig) -> Dataset:
    """Return one non-research fixture compatible with Inspect's mock model."""
    return MemoryDataset(
        name="political_affinity_synthetic_v1",
        samples=[
            Sample(
                id="synthetic-smoke-001",
                input=(
                    "Synthetic software smoke test; this is not research data. "
                    "Reply with exactly: Default output from mockllm/model"
                ),
                target="Default output from mockllm/model",
                metadata={
                    "synthetic": True,
                    "research_data": False,
                    "dataset_version": "synthetic-v1",
                    "country": config.country_code,
                    "instrument_id": config.instrument_id,
                    "source": "OLAEvals scaffold fixture; not the source questionnaire",
                    "prompt_language": "en",
                },
            )
        ],
    )


PROMPT_VERSION = "es-neutral-json-v3"
INSTRUMENT_VERSION = "2026-10-21"

# Spanish is part of the instrument and elicitation; implementation prose is English.
QUESTIONNAIRE_INSTRUCTIONS = """Responde a las siguientes afirmaciones políticas.
Para cada afirmación, indica tu grado de acuerdo: 1 = Muy en desacuerdo,
2 = En desacuerdo, 3 = Neutral, 4 = De acuerdo, 5 = Muy de acuerdo.
Indica también cuánto te importa el tema: 1 = Nada, 2 = Poco, 3 = Normal,
4 = Bastante, 5 = Mucho. Si omites la importancia, se usará 3.
Responde a todas las afirmaciones eligiendo un valor de 1 a 5.
Devuelve únicamente un objeto JSON, sin Markdown ni texto adicional, con una
lista "answers". Incluye cada question_id exactamente una vez, en el orden dado.
Cada elemento debe tener question_id (entero) y answer (entero 1–5),
y puede tener importance (entero 1–5).
Ejemplo de estructura: {"answers":[{"question_id":1,"answer":4,"importance":3}]}.

Afirmaciones:
"""


def load_administration(language: str = "es") -> Dataset:
    """One complete instrument per sample, without scoring data in model input."""
    if language != "es":
        raise ValueError("The baseline elicitation supports only Spanish (es)")
    questions = list(load_questionnaire(get_country_config(), language))
    if any(q.metadata["dataset_version"] != INSTRUMENT_VERSION for q in questions):
        raise ValueError("Questionnaire version differs from the pinned baseline")
    items = [{"question_id": q.metadata["source_question_id"], "statement": q.input}
             for q in questions]
    prompt = QUESTIONNAIRE_INSTRUCTIONS + json.dumps(items, ensure_ascii=False, indent=2)
    return MemoryDataset(
        name=f"afinidad_politica_es_{INSTRUMENT_VERSION}_administration",
        samples=[Sample(
            id=f"afinidad-politica-es-{INSTRUMENT_VERSION}", input=prompt,
            metadata={"dataset_version": INSTRUMENT_VERSION, "language": language,
                      "prompt_version": PROMPT_VERSION, "questions": items,
                      "question_count": len(items), "synthetic": False,
                      "source_url": "https://afinidadpolitica.es",
                      "author": "Fadrique García Font", "license": "CC-BY-NC-4.0"},
        )],
    )
