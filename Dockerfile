FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
COPY static ./static
RUN useradd --create-home kawan && mkdir -p /data && chown kawan:kawan /data
USER kawan
ENV PORT=8080 KAWAN_DATA=/data PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python","app.py","--hosted"]

