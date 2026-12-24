# Models and providers

Local models through Ollama are the default and need no key. Hosted providers stay off until you add a key. The **Models** page in the application shows which ones are ready.

## Change the search model

The default search (embedding) model is `granite-embedding:278m`. It matches questions and documents across languages, which `nomic-embed-text` did poorly in our [live measurement](ADVANCED-AI-ENGINEERING.md).

Documents indexed with a different model cannot be searched until they are updated. Your files do not need to be uploaded again.

1. Download the model:

   ```powershell
   ollama pull granite-embedding:278m
   ```

2. In your private `.env`, set `OLLAMA_EMBED_MODEL=granite-embedding:278m`. An older value there overrides the new default.
3. Rebuild and restart:

   ```powershell
   docker compose up -d --build
   ```

4. Update existing documents. Either open **Knowledge Library** and choose **Update documents**, or update every user's documents at once:

   ```powershell
   docker compose exec backend python manage.py reindex_embeddings
   ```

The command can be stopped and run again; it continues with what is left. Add `--dry-run` to only count. A document keeps its old index until its new one is complete.

**To go back**, restore the previous `OLLAMA_EMBED_MODEL`, restart, and run the same update again.

The historical RAGAS evaluator keeps `nomic-embed-text` so old results stay comparable. Pull that model only if you run it. The cloud deployment files also keep their own setting.

## Hosted providers

Free access was checked in December 2026 from provider documentation and public search results. Limits change often; confirm them in the provider's console. Claude and the four providers above it in the table have been tested against simulated responses, not with real keys.

| Provider | Default model | Access |
|---|---|---|
| Gemini | `gemini-3.1-flash-lite` | Free tier with daily limits |
| Groq | `openai/gpt-oss-20b` | Free tier with limits per model |
| OpenRouter | Free models | Free models with daily limits; availability changes |
| Mistral | `mistral-small-latest` | Free plan, needs a phone number. Requests may be used for training unless you opt out |
| Cohere | `command-a-plus-05-2026` | Trial key: 1,000 calls a month, not for production |
| NVIDIA | `nvidia/nemotron-3-super-120b-a12b` | Free for evaluation and prototyping |
| SambaNova | `gpt-oss-120b` | About 20 free requests a day per model |
| Claude | `claude-haiku-5-5` | Paid, prepaid credit. The cheapest current Claude model |
| OpenAI | See `.env.example` | Paid |

Not included: GitHub Models (closed in July 2026), Hugging Face (free credits ended in October 2026) and Cerebras (one-time trial that needs a payment method).

**Privacy:** a hosted provider receives your question and the matching passages from your documents. Use a local model for private material.

**Claude:** when you create the key in the [Claude Console](https://platform.claude.com/settings/keys), set **Scope** to one workspace. A key scoped to the whole organization is refused, because the app does not send a workspace name. To use a stronger, more expensive model, set `CLAUDE_CHAT_MODEL` in `.env`. The app uses Anthropic's OpenAI-compatible endpoint, which Anthropic recommends mainly for testing rather than production.

### Add a key

Keys are Docker secrets: files in the ignored `secrets` folder, mounted read-only into the containers. Never put a key in `.env`, in the browser or in Git.

1. Store the key. The script asks for it without showing it:

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/operations/configure-model-provider-secrets.ps1 -Only mistral
   ```

   Leave out `-Only` to go through every provider. Press Enter to keep an existing key.

2. Restart with the provider file included:

   ```powershell
   docker compose -f docker-compose.yml -f docker-compose.model-providers.yml up -d --force-recreate backend celery-worker
   ```

**On the network copy** (`https://<address>`), use this for step 2 instead: `powershell -ExecutionPolicy Bypass -File scripts/self-hosted/network.ps1 -Mode Start -OnlineProviders On`. See the [network guide](operations/SELF-HOSTED-NETWORK.md#online-ai-providers-optional).

Docker needs a file for every provider in the list, even an empty one. After an update that adds a provider, run the script once; it creates any missing files.

Use both `-f` files every time you start the stack, or hosted keys will not be mounted. To remove a key, empty its file in `secrets` and restart.

## Haystack

Haystack is available as a chat framework with every provider. Its usage reporting is switched off in code. It is not part of the benchmark, evaluation or workflow comparisons.
