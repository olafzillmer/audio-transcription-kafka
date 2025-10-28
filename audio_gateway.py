import os
import json
import uuid
from datetime import datetime
from flask import Flask, request, jsonify
from werkzeug.utils import secure_filename
from redis import Redis
from rq import Queue
from rq.exceptions import NoSuchJobError
import logging
from config import Config

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def create_app(testing=False):
    app = Flask(__name__)
    app.config.update({
        'TESTING': testing,
        'API_KEY': Config.API_KEY,
        'UPLOAD_FOLDER': Config.UPLOAD_FOLDER,
        'MAX_CONTENT_LENGTH': Config.MAX_CONTENT_LENGTH
    })
    
    # Ensure upload folder exists
    Config.ensure_upload_folder()

    # Initialize Redis Queue
    if not testing:
        try:
            redis_conn = Config.get_redis_connection()
            queue = Queue(Config.REDIS_QUEUE_NAME, connection=redis_conn)
            app.redis_queue = queue
            app.redis_conn = redis_conn
            logger.info(f"Redis Queue connected to {Config.REDIS_HOST}:{Config.REDIS_PORT}")
        except Exception as e:
            logger.error(f"Failed to connect to Redis: {e}")
            raise
    else:
        app.redis_queue = None  # Will be mocked in tests
        app.redis_conn = None

    def allowed_file(filename):
        """Check if uploaded file has allowed extension"""
        ALLOWED_EXTENSIONS = {'mp3', 'm4a', 'wav', 'flac'}
        return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

    @app.route('/upload', methods=['POST'])
    def upload_audio():
        """Handle MP3/audio file upload and send to Kafka queue"""
        # API Key validation (migrated from original app.py)
        api_key = request.headers.get('X-API-Key')
        if not api_key or api_key != app.config['API_KEY']:
            logger.warning(f"Unauthorized access attempt with key: {api_key}")
            return jsonify({"error": "Unauthorized"}), 401
        
        # File validation (migrated and enhanced)
        if 'file' not in request.files:
            return jsonify({"error": "No file part"}), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({"error": "No selected file"}), 400
        
        if not allowed_file(file.filename):
            return jsonify({"error": "Invalid file type. Allowed: mp3, m4a, wav, flac"}), 400

        try:
            # Save file securely (migrated from original)
            filename = secure_filename(file.filename)
            # Add timestamp to prevent filename collisions
            timestamp_filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{filename}"
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], timestamp_filename)
            file.save(filepath)
            
            # Generate unique request ID
            request_id = str(uuid.uuid4())

            # Enqueue job to Redis Queue (replaces Kafka)
            if app.redis_queue:
                from transcription_service import process_transcription_job

                job = app.redis_queue.enqueue(
                    process_transcription_job,
                    filepath=filepath,
                    original_filename=filename,
                    request_id=request_id,
                    job_id=request_id,  # Use request_id as job_id for tracking
                    job_timeout='1h',  # Timeout for long transcriptions
                    result_ttl=86400,  # Keep results for 24h
                    failure_ttl=86400  # Keep failures for 24h
                )
                logger.info(f"Job enqueued to Redis Queue: {request_id} (Job: {job.id})")

            logger.info(f"Audio file queued for transcription: {request_id}")
            return jsonify({
                "message": "Audio file queued for transcription",
                "request_id": request_id,
                "original_filename": filename
            }), 202
            
        except Exception as e:
            logger.error(f"Error during upload: {e}")
            # Clean up file if processing failed
            if 'filepath' in locals() and os.path.exists(filepath):
                os.remove(filepath)

            # Check if it's a Redis connection error
            if 'redis' in str(type(e).__name__.lower()) or 'connection' in str(e).lower():
                return jsonify({"error": "Service temporarily unavailable. Please try again later."}), 503
            else:
                return jsonify({"error": "Internal server error"}), 500

    @app.route('/health', methods=['GET'])
    def health_check():
        """Health check endpoint"""
        health_status = {"status": "Audio-Gateway is healthy"}

        # Add Redis connectivity check
        if app.redis_conn:
            try:
                # Quick ping to check if Redis is responsive
                app.redis_conn.ping()
                health_status["redis"] = "connected"
                health_status["queue_length"] = len(app.redis_queue)
            except Exception as e:
                health_status["redis"] = "disconnected"
                health_status["error"] = str(e)
        else:
            health_status["redis"] = "testing_mode"

        return jsonify(health_status), 200

    @app.route('/status/<request_id>', methods=['GET'])
    def get_status(request_id):
        """Get processing status for a request ID"""
        from rq.job import Job

        try:
            # Try to fetch the job from Redis
            job = Job.fetch(request_id, connection=app.redis_conn)

            response = {
                "request_id": request_id,
                "status": job.get_status(),
                "created_at": job.created_at.isoformat() if job.created_at else None,
                "started_at": job.started_at.isoformat() if job.started_at else None,
                "ended_at": job.ended_at.isoformat() if job.ended_at else None,
                "websocket_url": f"ws://{Config.WEBSOCKET_HOST}:{Config.WEBSOCKET_PORT}"
            }

            # Add result if job is finished
            if job.is_finished:
                response["result"] = "Check WebSocket for full transcription results"

            # Add error if job failed
            if job.is_failed:
                response["error"] = job.exc_info

            return jsonify(response), 200

        except NoSuchJobError:
            return jsonify({
                "request_id": request_id,
                "status": "not_found",
                "message": "Job not found. It may have expired or never existed.",
                "websocket_url": f"ws://{Config.WEBSOCKET_HOST}:{Config.WEBSOCKET_PORT}"
            }), 404
        except Exception as e:
            logger.error(f"Error fetching job status: {e}")
            return jsonify({"error": "Failed to fetch job status"}), 500

    @app.teardown_appcontext
    def close_redis_connection(error):
        """Cleanup Redis connection on app teardown"""
        if hasattr(app, 'redis_conn') and app.redis_conn:
            app.redis_conn.close()

    return app

def main():
    """Entry point for running the Audio-Gateway"""
    app = create_app(testing=False)
    logger.info(f"Starting Audio-Gateway on {Config.GATEWAY_HOST}:{Config.GATEWAY_PORT}")
    logger.info(f"Redis Queue: {Config.REDIS_QUEUE_NAME} @ {Config.REDIS_HOST}:{Config.REDIS_PORT}")
    logger.info(f"Upload Folder: {Config.UPLOAD_FOLDER}")
    
    app.run(
        host=Config.GATEWAY_HOST,
        port=Config.GATEWAY_PORT,
        debug=False,
        threaded=True
    )

if __name__ == '__main__':
    main()