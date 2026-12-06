#!/bin/bash
# Start a headless PulseAudio with a mono 48 kHz null sink "tank" whose monitor is the
# virtual microphone, then run the demo. Optional DEMO_TX=1 also smoke-tests transmitter.py.
set -e
export PULSE_RUNTIME_PATH=/tmp/pulse; mkdir -p $PULSE_RUNTIME_PATH
pulseaudio -D --exit-idle-time=-1 --disallow-exit -n \
  -L "module-native-protocol-unix" \
  -L "module-null-sink sink_name=tank rate=48000 channels=1 format=s16le sink_properties=device.description=tank" \
  -L "module-null-sink sink_name=CM106 rate=48000 channels=4 sink_properties=device.description=CM106" \
  --log-target=stderr 2>/tmp/pulse.log || { cat /tmp/pulse.log; exit 1; }
for i in $(seq 20); do pactl info >/dev/null 2>&1 && break; sleep 0.5; done
pactl set-default-source tank.monitor
pactl set-default-sink tank
cd /opt/uwpr
python3 docker/run_demo.py 2>&1 | grep -v -E "^ALSA lib|^Expression 'alsa|^Cannot connect to server|^jack"
status=${PIPESTATUS[0]}
if [ "${DEMO_TX:-0}" = "1" ]; then python3 docker/tx_smoke.py; fi
exit $status
