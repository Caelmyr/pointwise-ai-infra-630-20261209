FROM python:3.11-slim
WORKDIR /anchor
COPY . .
ENTRYPOINT ["python3", "-B", "-m", "anchorrun"]
