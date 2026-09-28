FROM python:3.11-slim


# make python print everything immediately + no pycache
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1   



# set working directory
WORKDIR /code


# copy requirements first (for layer caching)
COPY requirements.txt .

# install python deps
RUN pip install --no-cache-dir -r requirements.txt


# copy application code
COPY . .



# create non-root user and switch to run as them
RUN useradd -m -u 1000 processor
USER processor



# expose port
EXPOSE 8000


# Start the app on port 8000 IN CONTAINER (not 8001)
CMD ["uvicorn", "app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]