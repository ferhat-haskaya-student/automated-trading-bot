FROM python:3.13-slim

WORKDIR /app

# Copy only what the installation needs.
COPY pyproject.toml ./
COPY src ./src

# Install without the dev tools. The pip cache would only make the image larger.
RUN pip install --no-cache-dir .

# The bot does not need the rights of root, so it gets its own user.
# The fixed number 1000 makes it possible to give this user rights to folders on Linux.
# The bot can write only to these two folders in /app.
RUN useradd --uid 1000 bot && mkdir data reports && chown bot data reports

# Everything after this line, and the bot itself, runs as this user.
USER bot

# This comes after the installation, so a new commit does not repeat it.
ARG GIT_COMMIT=unknown
ENV GIT_COMMIT=$GIT_COMMIT

# "docker stop" sends this signal, which is the same one as Ctrl+C.
# The bot would not react to the usual signal, and Docker would kill it without a message.
STOPSIGNAL SIGINT

# The list form starts the bot without a shell, so it receives stop signals directly.
ENTRYPOINT ["tradingbot"]
# This is used when no command is given.
CMD ["--help"]
