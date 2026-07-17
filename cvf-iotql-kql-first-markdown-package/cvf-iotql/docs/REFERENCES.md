# References and Official Documentation

**Accessed:** 2026-07-16

Use primary documentation for implementation decisions. Recheck these sources before pinning versions or publishing reproducibility instructions because product behavior and documentation can change.

## Microsoft: Azure Data Explorer and KQL

1. **Install the Azure Data Explorer Kusto emulator**  
   https://learn.microsoft.com/en-us/azure/data-explorer/kusto-emulator-install

2. **Azure Data Explorer Kusto emulator overview and limitations**  
   https://learn.microsoft.com/en-us/azure/data-explorer/kusto-emulator-overview

3. **Kusto Query Language overview**  
   https://learn.microsoft.com/en-us/kusto/query/

4. **Detect and forecast anomalies using KQL time series**  
   https://learn.microsoft.com/en-us/kusto/query/anomaly-detection?view=microsoft-fabric

5. **`make-series` operator**  
   https://learn.microsoft.com/en-us/kusto/query/make-series-operator?view=microsoft-fabric

6. **`series_decompose_anomalies()`**  
   https://learn.microsoft.com/en-us/kusto/query/series-decompose-anomalies-function?view=microsoft-fabric

7. **`series_fill_forward()`**  
   https://learn.microsoft.com/en-us/kusto/query/series-fill-forward-function?view=microsoft-fabric

8. **Kusto Python SDK documentation**  
   https://learn.microsoft.com/en-us/azure/data-explorer/python-query-data

## OpenAI: Codex project guidance

1. **Codex CLI**  
   https://developers.openai.com/codex/cli

2. **Custom instructions with `AGENTS.md`**  
   https://developers.openai.com/codex/agent-configuration/agents-md

3. **Using `PLANS.md` for long-horizon work**  
   https://developers.openai.com/cookbook/articles/codex_exec_plans

4. **Codex best practices**  
   https://developers.openai.com/codex/learn/best-practices

5. **Build Codex skills**  
   https://developers.openai.com/codex/build-skills

## Google: Gemma 4 model and tuning guidance

1. **Gemma 4 model overview and inference-memory estimates**  
   https://ai.google.dev/gemma/docs/core

2. **Gemma 4 model card and architecture table**  
   https://ai.google.dev/gemma/docs/core/model_card_4

3. **Fine-tune Gemma with Hugging Face Transformers and QLoRA**  
   https://ai.google.dev/gemma/docs/core/huggingface_text_finetune_qlora

4. **Gemma 4 thinking mode**  
   https://ai.google.dev/gemma/docs/capabilities/thinking

5. **Gemma 4 Multi-Token Prediction and assistant drafters**  
   https://ai.google.dev/gemma/docs/mtp/mtp

6. **Primary Gemma 4 12B instruction checkpoint**  
   https://huggingface.co/google/gemma-4-12B-it

## Hugging Face: preference training

1. **TRL DPO Trainer documentation**  
   https://huggingface.co/docs/trl/dpo_trainer

## Methodological references to add during literature review

The implementation package intentionally does not lock a bibliography for model adaptation. Before the research paper is drafted, add primary sources for:

- Direct Preference Optimization.
- Contextual or constrained preference optimization from verbal feedback.
- LoRA and QLoRA.
- Reflexion-style verbal reinforcement learning.
- Interval-based anomaly-detection evaluation.
- Time-series anomaly benchmark methodology.
- Feedback poisoning and preference-data poisoning.
- Fine-tuning privacy and memorization.

Record the exact paper version and access date used by the final study.
