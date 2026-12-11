# citewise web UI in a container.
#   docker build -t citewise .
#   docker run --rm -p 8000:8000 --env-file .env citewise
# then open http://localhost:8000. API keys come from your .env file at run time;
# they are never baked into the image.
FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir ".[gemini,pdf,openai,web]"
COPY examples ./examples

RUN useradd --create-home citewise && chown -R citewise /app
USER citewise

EXPOSE 8000
# Build the search index on start (needs GEMINI_API_KEY; skipped without it, and the agent
# then reads documents directly), then serve the sample handbook.
CMD ["sh", "-c", "citewise index examples/handbook || echo 'index skipped'; exec citewise serve --docs examples/handbook --host 0.0.0.0 --port 8000"]
