# Audio Transcription Service mit Redis Queue

> **Hinweis:** Dies ist die **vereinfachte Redis-Version** des Audio-Transkriptions-Systems.
> Für die Kafka-Version siehe Branch `main` und `README.md`
>
> **Vergleich beider Versionen:** Siehe [REDIS_VS_KAFKA.md](REDIS_VS_KAFKA.md)

Ein schlankes, Redis-basiertes System für Audio-Transkription mit AI-Models (Whisper). Das System besteht aus drei einfachen Komponenten: **Audio-Gateway**, **RQ Workers** und **WebSocket-Server**.

## 🏗️ Architektur (Vereinfacht)

```
┌─────────────────┐    ┌─────────────────┐    ┌─────────────────────┐
│   Audio-Gateway │    │   Redis Queue   │    │    RQ Workers       │
│   (Flask)       │───▶│   (RQ)          │───▶│   (Background)      │
│                 │    │                 │    │                     │
└─────────────────┘    └─────────────────┘    └─────────────────────┘
        ▲                                              │
        │                                              ▼
┌─────────────────┐                          ┌─────────────────────┐
│     Client      │                          │    WebSocket        │
│   (curl, web)   │◀─────────────────────────│    Updates          │
└─────────────────┘                          └─────────────────────┘
```

### Unterschiede zu Kafka-Version:

| Feature | Kafka Version | Redis Version |
|---------|--------------|---------------|
| **Message Queue** | Kafka Broker | Redis + RQ |
| **Infrastruktur** | Zookeeper + Kafka | Nur Redis |
| **RAM Bedarf** | 2-4 GB | 50-100 MB |
| **Setup-Zeit** | 30-60 min | 5-10 min |
| **Code-Zeilen** | 570 | 452 (-21%) |
| **Job-Status** | Manuell | Built-in |
| **Kosten (Cloud)** | ~$300/Monat | ~$20/Monat |

## 🚀 Quick Start

### 1. Installation

```bash
# Repository klonen
git clone <your-repo>
cd audio-transcription-kafka

# Checkout Redis-Branch
git checkout claude/redis-alternative-011CUaGzuoeXoeF93GRWwtzw

# Python Environment
python -m venv venv
source venv/bin/activate  # Linux/Mac

# Dependencies installieren
pip install -r requirements.txt
```

### 2. Redis Setup

**Option A: Lokal installieren**
```bash
# Ubuntu/Debian
sudo apt update
sudo apt install redis-server
sudo systemctl start redis-server

# macOS
brew install redis
brew services start redis

# Verify
redis-cli ping  # Should return "PONG"
```

**Option B: Docker (Empfohlen für Development)**
```bash
docker run -d --name redis -p 6379:6379 redis:alpine
```

### 3. Konfiguration

Erstelle eine `.env` Datei:

```bash
# Redis Configuration
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0
REDIS_PASSWORD=  # Optional, leer für lokal
REDIS_QUEUE_NAME=audio-transcription

# API Security
API_KEY=your-super-secret-api-key-here

# File Handling
UPLOAD_FOLDER=/tmp/audio
MAX_CONTENT_LENGTH=104857600  # 100MB

# Services
GATEWAY_HOST=127.0.0.1
GATEWAY_PORT=5000
WEBSOCKET_HOST=127.0.0.1
WEBSOCKET_PORT=8765

# AI Model Configuration
MODEL_ID=openai/whisper-small
GPU_DEVICE=cpu  # oder 'cuda' für GPU
```

### 4. Services starten

**Terminal 1: Audio-Gateway**
```bash
python audio_gateway.py
```

**Terminal 2: RQ Worker (Transkription)**
```bash
rq worker audio-transcription
```

**Terminal 3: WebSocket Server (Optional, für Real-time Updates)**
```bash
python transcription_service.py
```

**Terminal 4: RQ Dashboard (Optional, für Monitoring)**
```bash
rq-dashboard
# Öffne http://localhost:9181
```

### One-Line Start (für Production)
```bash
# Alle Services mit Screen/Tmux
screen -dmS redis redis-server
screen -dmS gateway python audio_gateway.py
screen -dmS worker rq worker audio-transcription
screen -dmS websocket python transcription_service.py
```

## 📡 API Usage

### Health Check

```bash
curl http://localhost:5000/health
```

**Response:**
```json
{
  "status": "Audio-Gateway is healthy",
  "redis": "connected",
  "queue_length": 0
}
```

### Audio Upload

```bash
curl -X POST http://localhost:5000/upload \
  -H "X-API-Key: your-super-secret-api-key-here" \
  -F "file=@your_audio.mp3"
```

**Response:**
```json
{
  "message": "Audio file queued for transcription",
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "original_filename": "your_audio.mp3"
}
```

### Status abfragen (NEU in Redis-Version!)

```bash
curl http://localhost:5000/status/550e8400-e29b-41d4-a716-446655440000
```

**Response:**
```json
{
  "request_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "finished",
  "created_at": "2025-10-28T14:30:00",
  "started_at": "2025-10-28T14:30:02",
  "ended_at": "2025-10-28T14:32:15",
  "websocket_url": "ws://localhost:8765"
}
```

**Mögliche Status:**
- `queued` - Job wartet in Queue
- `started` - Transkription läuft
- `finished` - Erfolgreich abgeschlossen
- `failed` - Fehler aufgetreten
- `not_found` - Job existiert nicht (oder abgelaufen)

## 🎛️ RQ Worker Management

### Multiple Workers starten (für Parallelisierung)

```bash
# 4 parallele Workers
for i in {1..4}; do
  rq worker audio-transcription --name worker-$i &
done
```

### Worker-Status überwachen

```bash
# CLI
rq info

# Dashboard (Browser)
rq-dashboard  # http://localhost:9181
```

### Failed Jobs verwalten

```bash
# Liste failed jobs
rq info --only-failed

# Retry failed job
python -c "
from redis import Redis
from rq import Queue
from rq.job import Job

redis = Redis()
job = Job.fetch('job-id', connection=redis)
job.retry()
"

# Clear all failed jobs
rq empty --queue audio-transcription --failed
```

## 🔌 WebSocket (Unchanged)

WebSocket-Client-Code ist identisch zur Kafka-Version. Siehe `README.md` für JavaScript/Python-Beispiele.

## 🧪 Testing

```bash
# Unit Tests
pytest tests/ -v

# Mit Coverage
pytest tests/ --cov=. --cov-report=html
```

## 🔧 Troubleshooting

### Redis Connection Error
```
ERROR - Failed to connect to Redis: Error 111 connecting to localhost:6379. Connection refused.
```

**Solution:**
```bash
# Check if Redis is running
redis-cli ping

# If not, start Redis
sudo systemctl start redis-server  # Linux
brew services start redis  # macOS

# Or Docker
docker start redis
```

### Worker not processing jobs
```bash
# Check if worker is running
rq info

# If no workers, start one
rq worker audio-transcription

# Check for errors in worker logs
rq worker audio-transcription --verbose
```

### Jobs stuck in queue

```bash
# Check queue length
redis-cli LLEN rq:queue:audio-transcription

# Clear queue (CAREFUL!)
redis-cli DEL rq:queue:audio-transcription

# Restart worker
pkill -f "rq worker"
rq worker audio-transcription
```

## 📊 Monitoring

### Built-in RQ Dashboard

```bash
rq-dashboard --redis-host localhost --redis-port 6379
```

Features:
- ✅ Real-time queue stats
- ✅ Worker status
- ✅ Failed job details
- ✅ Job retry
- ✅ Queue management

### CLI Monitoring

```bash
# Watch queue in real-time
watch -n 1 'rq info'

# Redis stats
redis-cli INFO stats
```

### Prometheus Metrics (Optional)

```python
# Install: pip install rq-exporter
from rq_exporter import RQCollector
from prometheus_client import start_http_server

collector = RQCollector()
start_http_server(9540)  # Metrics auf :9540/metrics
```

## ⚡ Performance Tuning

### Redis Optimization

```bash
# /etc/redis/redis.conf
maxmemory 256mb
maxmemory-policy allkeys-lru

# Persistence (für Job-Recovery)
appendonly yes
appendfsync everysec
```

### RQ Worker Optimization

```bash
# Multiple workers für Parallelisierung
NUM_WORKERS=4
for i in $(seq 1 $NUM_WORKERS); do
  rq worker audio-transcription --name worker-$i &
done

# Worker mit mehr RAM
rq worker audio-transcription --worker-class rq.Worker
```

### Job TTL Configuration

```python
# In audio_gateway.py
job = queue.enqueue(
    process_transcription_job,
    ...,
    result_ttl=86400,  # Results bleiben 24h
    failure_ttl=86400,  # Failures bleiben 24h
    job_timeout='2h'    # Max 2h für einen Job
)
```

## 🚀 Production Deployment

### systemd Service (Audio-Gateway)

```ini
# /etc/systemd/system/audio-gateway.service
[Unit]
Description=Audio Gateway Service
After=network.target redis.service

[Service]
Type=simple
User=audiouser
WorkingDirectory=/opt/audio-transcription
ExecStart=/opt/audio-transcription/venv/bin/python audio_gateway.py
Restart=always

[Install]
WantedBy=multi-user.target
```

### systemd Service (RQ Workers)

```ini
# /etc/systemd/system/rq-worker@.service
[Unit]
Description=RQ Worker %i
After=network.target redis.service

[Service]
Type=simple
User=audiouser
WorkingDirectory=/opt/audio-transcription
ExecStart=/opt/audio-transcription/venv/bin/rq worker audio-transcription --name worker-%i
Restart=always

[Install]
WantedBy=multi-user.target
```

**Starten:**
```bash
# 4 Workers
sudo systemctl enable --now audio-gateway
sudo systemctl enable --now rq-worker@{1..4}
sudo systemctl enable --now websocket-server
```

### Docker Compose

```yaml
version: '3.8'

services:
  redis:
    image: redis:alpine
    ports:
      - "6379:6379"
    volumes:
      - redis-data:/data

  audio-gateway:
    build: .
    command: python audio_gateway.py
    ports:
      - "5000:5000"
    depends_on:
      - redis
    env_file:
      - .env

  rq-worker:
    build: .
    command: rq worker audio-transcription
    depends_on:
      - redis
    env_file:
      - .env
    deploy:
      replicas: 4  # 4 parallel workers

  websocket:
    build: .
    command: python transcription_service.py
    ports:
      - "8765:8765"
    depends_on:
      - redis
    env_file:
      - .env

volumes:
  redis-data:
```

**Start:**
```bash
docker-compose up -d
docker-compose scale rq-worker=4  # Scale workers
```

## 📈 Scaling Guide

### Vertical Scaling (Single Server)

```bash
# Mehr Workers
systemctl enable --now rq-worker@{5..8}

# Redis RAM erhöhen
# In /etc/redis/redis.conf
maxmemory 1gb
```

### Horizontal Scaling (Multiple Servers)

```bash
# Server 1: Redis + Gateway
redis-server
python audio_gateway.py

# Server 2-4: Workers
rq worker audio-transcription --url redis://server1:6379

# Oder mit Sentinal für HA
rq worker audio-transcription --url redis://sentinel-1:26379,sentinel-2:26379/mymaster
```

## 💾 Backup & Recovery

### Redis Backup

```bash
# RDB Snapshot
redis-cli BGSAVE

# Copy snapshot
cp /var/lib/redis/dump.rdb /backup/

# AOF (Append-Only File)
redis-cli BGREWRITEAOF
```

### Job Recovery

Falls Redis abstürzt:
```bash
# Mit AOF/RDB: Jobs werden automatisch restored
redis-server --appendonly yes

# Ohne Persistence: Jobs sind verloren
# → Clients müssen re-upload
```

## 🔄 Migration von Kafka

Falls du von der Kafka-Version migrierst:

```bash
# 1. Stop Kafka services
systemctl stop kafka
systemctl stop zookeeper

# 2. Start Redis
systemctl start redis-server

# 3. Switch branch
git checkout claude/redis-alternative-011CUaGzuoeXoeF93GRWwtzw

# 4. Update dependencies
pip install -r requirements.txt

# 5. Update .env (Redis statt Kafka)
# 6. Start services

# Jobs in Queue gehen verloren - OK für Audio-Transkription
```

## 📚 Weiterführende Dokumentation

- [Redis Queue (RQ) Docs](https://python-rq.org/)
- [Redis Documentation](https://redis.io/documentation)
- [Vergleich Kafka vs Redis](REDIS_VS_KAFKA.md)
- [Whisper Model Docs](https://huggingface.co/docs/transformers/model_doc/whisper)

## 🎯 Vorteile dieser Redis-Version

1. **Einfacher Setup** - 5 Minuten statt 30
2. **Weniger Code** - 21% weniger Zeilen
3. **Native Job-Status** - Built-in Tracking
4. **Günstiger** - 90% Kostenersparnis in Cloud
5. **Besseres Monitoring** - RQ Dashboard out-of-the-box
6. **Kleinerer Footprint** - 50 MB RAM statt 2-4 GB

## ⚠️ Wann Kafka besser ist

- Throughput > 10.000 Jobs/Tag
- Multi-Region Deployment nötig
- Event-Streaming statt nur Queue
- Kafka bereits in Infrastruktur

Siehe [REDIS_VS_KAFKA.md](REDIS_VS_KAFKA.md) für detaillierten Vergleich.

---

**Happy Transcribing! 🎵**
