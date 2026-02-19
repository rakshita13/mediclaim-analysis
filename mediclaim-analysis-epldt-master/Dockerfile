FROM quay.io/katonic/katonic-base-images:python-py312
WORKDIR /app

COPY .streamlit .streamlit

COPY app.py .
COPY agents.py .
COPY tools.py .
COPY prompts.py .
COPY style.css .
COPY logo.png .
#COPY sample_data sample_data
COPY .env .
COPY requirements.txt .

RUN  apt-get update && \
     apt-get install -y \
        poppler-utils \
        ffmpeg \
        libsm6 \
        libxext6 && \
     apt-get clean && \
     rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 8050

# Run Streamlit
CMD ["streamlit", "run", "app.py", "--server.port=8050", "--server.address=0.0.0.0", "--logger.level=error"]
