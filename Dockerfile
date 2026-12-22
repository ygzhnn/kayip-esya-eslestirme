FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
# easyocr ağırlıkları da model-cache volume'una insin
ENV EASYOCR_MODULE_PATH=/root/.cache/easyocr

# CPU sürümü: imaj küçük kalsın, her makinede çalışsın
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY configs ./configs
COPY scripts ./scripts

EXPOSE 8000
CMD ["uvicorn", "lostfound.web.main:app", "--host", "0.0.0.0", "--port", "8000"]
