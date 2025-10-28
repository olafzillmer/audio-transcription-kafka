import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    """Shared configuration for Audio-Gateway and Transcription-Service"""

    # Redis Configuration (replaces Kafka)
    REDIS_HOST = os.getenv('REDIS_HOST', 'localhost')
    REDIS_PORT = int(os.getenv('REDIS_PORT', 6379))
    REDIS_DB = int(os.getenv('REDIS_DB', 0))
    REDIS_PASSWORD = os.getenv('REDIS_PASSWORD', None)
    REDIS_QUEUE_NAME = os.getenv('REDIS_QUEUE_NAME', 'audio-transcription')
    
    # File Handling
    UPLOAD_FOLDER = os.getenv('UPLOAD_FOLDER', '/tmp/audio')
    MAX_CONTENT_LENGTH = int(os.getenv('MAX_CONTENT_LENGTH', 100 * 1024 * 1024))  # 100MB
    
    # Audio-Gateway
    API_KEY = os.getenv('API_KEY', 'your-secret-api-key')
    GATEWAY_HOST = os.getenv('GATEWAY_HOST', '127.0.0.1')
    GATEWAY_PORT = int(os.getenv('GATEWAY_PORT', 5000))
    
    # Transcription-Service  
    WEBSOCKET_HOST = os.getenv('WEBSOCKET_HOST', '127.0.0.1')
    WEBSOCKET_PORT = int(os.getenv('WEBSOCKET_PORT', 8765))
    
    # AI Model Configuration
    GPU_DEVICE = os.getenv('GPU_DEVICE', 'cpu')
    MODEL_ID = os.getenv('MODEL_ID', 'openai/whisper-small')
    
    @classmethod
    def ensure_upload_folder(cls):
        """Create upload folder if it doesn't exist"""
        os.makedirs(cls.UPLOAD_FOLDER, exist_ok=True)

    @classmethod
    def get_redis_connection(cls):
        """Get Redis connection with configuration from environment"""
        import redis
        return redis.Redis(
            host=cls.REDIS_HOST,
            port=cls.REDIS_PORT,
            db=cls.REDIS_DB,
            password=cls.REDIS_PASSWORD,
            decode_responses=False  # RQ handles encoding
        )