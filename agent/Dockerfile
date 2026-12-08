FROM public.ecr.aws/docker/library/python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY token_exchange.py app.py entrypoint.py check_mcp.py ./
RUN useradd --uid 10001 app && chown -R app /app
USER 10001
EXPOSE 8000
# Secrets come from Secrets Manager at start; Chainlit then reads them from the environment.
CMD ["python", "entrypoint.py", "chainlit", "run", "app.py", "--host", "0.0.0.0", "--port", "8000", "--headless"]
