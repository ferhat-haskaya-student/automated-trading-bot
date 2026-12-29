FROM python:3.13-slim

WORKDIR /app

# Copy only what the installation needs.
COPY pyproject.toml ./
COPY src ./src

# Install without the dev tools. The pip cache would only make the image larger.
RUN pip install --no-cache-dir .

# This comes after the installation, so a new commit does not repeat it.
ARG GIT_COMMIT=unknown
ENV GIT_COMMIT=$GIT_COMMIT

# The list form starts the bot without a shell, so it receives stop signals directly.
ENTRYPOINT ["tradingbot"]
CMD ["--help"]
