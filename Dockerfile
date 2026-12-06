# Headless replication of rpl-cmu/underwater-acoustic-pseudoranging (IROS 2022).
#
# The real system is a Raspberry Pi 4 + USB sound card + 4 underwater speakers (transmitter)
# and a Raspberry Pi Zero W + ICS43434 I2S MEMS microphone (receiver). None of that hardware
# exists here: the underwater acoustic channel is SIMULATED. docker/simulate_channel.py takes
# the transmitted 4-channel chirp sequence (templates/10ms_chirp_seq.wav), delays each speaker's
# chirp by the true range / 1480 m/s plus an unknown receiver clock bias, applies 1/r spreading,
# image-source multipath (surface, bottom, cylindrical tank wall), a reverberation tail and noise,
# and writes 48 kHz WAVs. A PulseAudio null sink inside the container is the "microphone":
# the WAV is played into it with paplay while the UNMODIFIED receiver.py functions
# (recorder() via PyAudio/PortAudio, reader() matched filter + pseudorange()) record from its
# monitor source.
#
# Build:  docker build --progress=plain -t osrr/rpl-cmu__underwater-acoustic-pseudoranging:demo .
# Run:    docker run --rm --cpus=3 --name osrr_uwpr osrr/rpl-cmu__underwater-acoustic-pseudoranging:demo
#         (env DEMO_TRIALS=<n per position> , DEMO_SEED=<int>, DEMO_SNR_DB=<dB>)
# Shell:  docker run --rm -it --cpus=3 osrr/rpl-cmu__underwater-acoustic-pseudoranging:demo bash
FROM python:3.10-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        pulseaudio pulseaudio-utils libasound2-plugins portaudio19-dev libsndfile1 gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir numpy==1.26.4 scipy==1.11.4 librosa==0.10.1 soundfile==0.12.1 \
        SoundCard==0.4.2 PyAudio==0.2.14

WORKDIR /opt/uwpr
COPY receiver.py transmitter.py ./
COPY templates ./templates
# transmitter.py loads the sequence from the absolute path /templates/...
COPY templates /templates
COPY docker ./docker
RUN chmod +x docker/*.sh

CMD ["/opt/uwpr/docker/run_demo.sh"]
