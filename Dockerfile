FROM python:3.11-slim


# make Python print everything immediately (good for Docker logs)
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1



# set working directory
WORKDIR /app


# install tools we need: gcc (for some Python packages), postgresql-client (to talk to database), curl (for health checks)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    postgresql-client \
    curl \
    && rm -rf /var/lib/apt/lists/*



# copy requirements first (for layer caching)
COPY requirements.txt .

# install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# copy application code
COPY . .




# create non-root user (called processor here - you can change name)
RUN useradd -m -u 1000 processor && chown -R processor:processor /app
USER processor


# expose port
EXPOSE 8000



# Start the app on port 8000 IN CONTAINER (not 8001)
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]