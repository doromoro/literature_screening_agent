# Screening Triage Agent

LLM-as-a-Judge / Agent-as-a-Judge scoping review의 title/abstract screening을 보조하는 Streamlit MVP입니다.

이 도구는 Rayyan CSV/XLSX 파일을 업로드하고, 선택한 ID/title/abstract 컬럼을 바탕으로 LLM이 `Include`, `Maybe`, `Exclude` 후보를 제안한 뒤 결과를 XLSX로 다운로드할 수 있게 합니다.

## 핵심 기준

criteria v2의 핵심 판단 기준은 두 가지입니다.

- Evaluator role: LLM 또는 LLM 기반 Agent가 judge, evaluator, critic, reviewer, verifier, scorer 등 평가자 역할을 하는가?
- Evaluated target: 평가 대상이 LLM/Agent 기반 시스템의 출력, 상호작용, 수행 과정 또는 과제 수행 결과인가?

둘 다 명확하면 `Include` 후보입니다. 둘 중 하나가 가능하지만 title/abstract에서 불명확하면 `Maybe`로 두고 human check을 수행합니다. 둘 중 하나가 명확히 범위 밖이면 `Exclude` 후보입니다.

`Exclude`는 명확한 제외 사유가 있을 때만 `needs_human_check=false`가 될 수 있습니다. `Include`와 `Maybe`는 항상 `needs_human_check=true`입니다.

non-text biomedical, multimodal perception, robotics, control, communication system 등 text-based LLM/Agent evaluator와 직접 관련성이 낮은 연구는 `E7`로 제외할 수 있습니다. 단, multimodal 또는 VLM 연구라도 text-based LLM/Agent judge/evaluator가 핵심 구성요소이면 `Maybe` 또는 `Include` 후보로 봅니다.

## 주요 기능

- CSV 또는 XLSX 업로드
- ID, title, abstract 컬럼 선택
- 기본 컬럼값: `key`, `title`, `abstract`
- `config/criteria.yaml`에서 screening criteria 로드
- `config/examples.yaml`에서 few-shot 예시 로드
- `examples.yaml`이 비어 있어도 실행 가능
- OpenRouter API 호출
- OpenRouter structured outputs 사용 및 실패 시 JSON object 모드로 fallback
- API를 호출하지 않는 demo mode
- First N records 또는 Random N records with seed 선택
- JSON parsing 및 로컬 schema validation
- 결과 테이블 표시 및 XLSX 다운로드

## 실행

### Poetry

```bash
poetry install
poetry run streamlit run app.py
```

### pip

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

## OpenRouter API 설정

실제 API key는 코드에 넣지 않습니다. 프로젝트 루트에 `.env` 파일을 직접 만들고 아래 값을 설정합니다.

```env
OPENROUTER_API_KEY=your_openrouter_api_key_here
```

`.env`는 `.gitignore`에 포함되어 있습니다.

## 설정 파일

`config/criteria.yaml`에는 criteria version, inclusion criteria, exclusion criteria, maybe criteria, human check rules가 들어 있습니다.

현재 기준 버전:

```yaml
version: "v2-2026-05-31"
```

`config/examples.yaml`은 few-shot 예시를 담습니다. 비어 있어도 실행됩니다.

```yaml
examples: []
```

## 출력 컬럼

결과 XLSX에는 다음 컬럼이 포함됩니다. 출력 컬럼 구조는 criteria v2에서도 유지됩니다.

- `record_id`
- `title`
- `decision_suggestion`
- `reason`
- `exclusion_reason_code`
- `exclusion_reason_if_any`
- `matched_inclusion_criteria`
- `matched_exclusion_criteria`
- `labels`
- `needs_human_check`
- `human_check_reason`
- `model_name`
- `criteria_version`
- `prompt_version`
- `raw_json`

`decision_suggestion`은 `Include`, `Maybe`, `Exclude` 중 하나입니다. `exclusion_reason_code`는 `NA` 또는 `E1`~`E7`입니다. `matched_inclusion_criteria`는 `I1`~`I5`, `matched_exclusion_criteria`는 `E1`~`E7`만 허용합니다.

문자열 필드에 값이 없으면 `NA`를 사용합니다. 배열 필드는 해당 항목이 없으면 `[]`를 사용합니다.

## Export Package

screening이 끝나면 기본 결과표와 함께 다음 export 파일을 내려받을 수 있습니다.

- `all_agent_results.xlsx`: 전체 agent screening 결과입니다. 원본 입력의 주요 bibliographic 컬럼과 agent output 컬럼을 함께 포함하며, `results`, `human_review_queue`, `summary` sheet를 제공합니다.
- `human_review_queue.xlsx`: 사람이 우선 검토해야 하는 문헌만 필터링한 파일입니다. `Include`, `Maybe`, 또는 `needs_human_check=true`인 record가 포함됩니다.
- `rayyan_human_review_queue_import.csv`: 새 Rayyan 프로젝트나 테스트 프로젝트에 import해서 human review queue만 확인하기 위한 CSV입니다.
- `export_package.zip`: 위 파일들을 한 번에 묶은 zip 파일입니다.

`human_review_queue.xlsx`에는 `review_priority`가 추가됩니다.

- `P1_Include`: `decision_suggestion == "Include"`
- `P2_Maybe`: `decision_suggestion == "Maybe"`
- `P3_Exclude_Needs_Check`: `decision_suggestion == "Exclude"`이고 `needs_human_check=true`
- `P4_Other`: 그 외

Rayyan import용 CSV는 기존 9,140건 review에 바로 덮어 넣기 위한 파일이 아닙니다. 별도 Rayyan 프로젝트 또는 테스트 프로젝트를 만든 뒤 먼저 import해서 확인하는 용도로 사용하세요. 원본 `notes`가 있으면 `original_notes`로 보존하고, agent screening 내용은 새 `notes`, `agent_screening_note`, `rayyan_notes_combined` 컬럼에 포함됩니다.

## Record Selection

screening 실행 전 처리할 record를 선택할 수 있습니다.

- `First N records`: 입력 파일의 위에서부터 N개를 선택합니다.
- `Random N records`: 전체 입력 데이터에서 N개를 무작위 선택합니다.

Random mode는 seed를 사용하므로 같은 파일, 같은 N, 같은 seed이면 같은 record가 선택됩니다. 선택된 원본 row는 결과와 같은 순서로 저장되어 export package에 사용됩니다.

## Label Taxonomy

`labels`는 보조 태그이며 최종 판단보다 우선하지 않습니다. 모델은 아래 taxonomy에서만 선택할 수 있습니다.

- `LLM-as-a-Judge`
- `Agent-as-a-Judge`
- `Healthcare`
- `Benchmark-related`
- `Metric-only`
- `Review`
- `Out-of-scope-target`
- `Internal-learning-signal`
- `Meta-evaluation`
- `Unclear`

## MVP 범위

이 MVP에는 Router, Critic, Audit, Calibration 기능을 포함하지 않습니다. 현재 목적은 업로드, 기본 LLM 판정, JSON validation, 결과 다운로드까지의 최소 실행 흐름을 검증하는 것입니다.
