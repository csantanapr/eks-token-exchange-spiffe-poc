FROM public.ecr.aws/docker/library/python:3.12-slim
WORKDIR /app
# requirements.lock pins every package (generated from requirements.txt with
# `uv pip compile requirements.txt -o requirements.lock`).
COPY requirements.lock .
RUN pip install --no-cache-dir --no-deps -r requirements.lock
COPY server.py .
USER 10001
EXPOSE 8080
CMD ["python", "server.py"]
