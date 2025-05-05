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



