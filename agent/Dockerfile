FROM public.ecr.aws/docker/library/python:3.12-slim
WORKDIR /app
# requirements.lock pins every package (generated from requirements.txt with
# `uv pip compile requirements.txt -o requirements.lock`).
COPY requirements.lock .
RUN pip install --no-cache-dir --no-deps -r requirements.lock
COPY token_exchange.py app.py entrypoint.py check_mcp.py show_tokens.py ./
RUN useradd --uid 10001 app && chown -R app /app
USER 10001
EXPOSE 8000
# Secrets come from Secrets Manager at start; Chainlit then reads them from the environment.
CMD ["python", "entrypoint.py", "chainlit", "run", "app.py", "--host", "0.0.0.0", "--port", "8000", "--headless"]
