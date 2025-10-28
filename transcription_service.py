import os
import json
import asyncio
import logging
from datetime import datetime
import websockets
import torch
from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor, pipeline

from config import Config
from transcription_logic import process_audio_file

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Global WebSocket clients registry
websocket_clients = {}  # {request_id: set_of_websocket_connections}

# Global AI pipeline (lazy loaded)
_pipeline_instance = None


def get_pipeline():
    """
    Lazy loading of AI model
    Loads the AI model and pipeline only once when first needed.
    """
    global _pipeline_instance

    if _pipeline_instance is None:
        logger.info("Pipeline not found. Initializing AI model for the first time...")
        device = Config.GPU_DEVICE
        model_id = Config.MODEL_ID
        torch_dtype = torch.float16 if "cuda" in device else torch.float32

        try:
            model = AutoModelForSpeechSeq2Seq.from_pretrained(
                model_id,
                torch_dtype=torch_dtype,
                low_cpu_mem_usage=True,
                use_safetensors=True,
            )
            model.to(device)
            processor = AutoProcessor.from_pretrained(model_id)

            _pipeline_instance = pipeline(
                "automatic-speech-recognition",
                model=model,
                tokenizer=processor.tokenizer,
                feature_extractor=processor.feature_extractor,
                max_new_tokens=128,
                chunk_length_s=30,
                batch_size=16,
                return_timestamps=False,
                torch_dtype=torch_dtype,
                device=device,
            )
            logger.info(f"AI Model loaded successfully on device {device}")
        except Exception as e:
            logger.error(f"Failed to load AI model: {e}")
            raise

    return _pipeline_instance


async def broadcast_to_clients(request_id, message):
    """Send WebSocket message to all clients listening for this request_id"""
    if request_id in websocket_clients:
        disconnected_clients = []
        for websocket in websocket_clients[request_id].copy():
            try:
                await websocket.send(json.dumps(message))
            except websockets.exceptions.ConnectionClosed:
                disconnected_clients.append(websocket)
            except Exception as e:
                logger.warning(f"Error sending message to WebSocket client: {e}")
                disconnected_clients.append(websocket)

        # Clean up disconnected clients
        for websocket in disconnected_clients:
            websocket_clients[request_id].discard(websocket)

        # Remove empty sets
        if not websocket_clients[request_id]:
            del websocket_clients[request_id]


def process_transcription_job(filepath, original_filename, request_id):
    """
    Process a single transcription task (RQ job function)
    This is called by RQ workers
    """
    logger.info(f"Starting transcription for request {request_id}")

    try:
        # Load AI pipeline (lazy loading)
        pipeline_instance = get_pipeline()

        # Process the audio file
        result_data = process_audio_file(filepath, pipeline_instance)

        # Success message
        success_message = {
            "type": "transcription_complete",
            "request_id": request_id,
            "status": "SUCCESS",
            "result": result_data,
            "completed_at": datetime.now().isoformat()
        }

        # Send via WebSocket if server is running
        try:
            asyncio.run(broadcast_to_clients(request_id, success_message))
        except RuntimeError:
            # WebSocket server might not be running in worker process
            logger.warning("WebSocket broadcast skipped - server not in same process")

        logger.info(f"Transcription completed for request {request_id}")
        return result_data

    except Exception as e:
        logger.error(f"Error during transcription of {request_id}: {e}")

        # Error message
        error_message = {
            "type": "transcription_error",
            "request_id": request_id,
            "status": "FAILURE",
            "error": str(e),
            "failed_at": datetime.now().isoformat()
        }

        # Send error via WebSocket
        try:
            asyncio.run(broadcast_to_clients(request_id, error_message))
        except RuntimeError:
            logger.warning("WebSocket broadcast skipped - server not in same process")

        raise  # Re-raise so RQ marks job as failed

    finally:
        # File cleanup
        if filepath and os.path.exists(filepath):
            try:
                os.remove(filepath)
                logger.info(f"Cleaned up file: {filepath}")
            except Exception as e:
                logger.warning(f"Failed to cleanup file {filepath}: {e}")


async def handle_websocket_client(websocket, path):
    """Handle individual WebSocket connections"""
    client_id = f"{websocket.remote_address[0]}:{websocket.remote_address[1]}"
    logger.info(f"WebSocket client connected: {client_id}")

    try:
        async for message in websocket:
            try:
                data = json.loads(message)

                if data.get("type") == "join":
                    # Client wants to listen for updates on a specific request
                    request_id = data.get("request_id")
                    if request_id:
                        if request_id not in websocket_clients:
                            websocket_clients[request_id] = set()
                        websocket_clients[request_id].add(websocket)
                        logger.info(f"Client {client_id} joined room: {request_id}")

                        # Send immediate acknowledgement
                        await websocket.send(json.dumps({
                            "type": "joined",
                            "request_id": request_id,
                            "message": "Listening for transcription updates"
                        }))

                elif data.get("type") == "get_status":
                    # Client requests current service status
                    from rq import Queue
                    redis_conn = Config.get_redis_connection()
                    queue = Queue(Config.REDIS_QUEUE_NAME, connection=redis_conn)

                    await websocket.send(json.dumps({
                        "type": "status_update",
                        "data": {
                            "status": "running",
                            "queue_length": len(queue),
                            "workers": len(queue.workers)
                        }
                    }))

            except json.JSONDecodeError:
                logger.warning(f"Invalid JSON from client {client_id}")

    except websockets.exceptions.ConnectionClosed:
        logger.info(f"WebSocket client disconnected: {client_id}")
    except Exception as e:
        logger.error(f"Error handling WebSocket client {client_id}: {e}")
    finally:
        # Clean up client from all rooms
        for request_id, client_set in list(websocket_clients.items()):
            client_set.discard(websocket)
            if not client_set:
                del websocket_clients[request_id]


async def start_websocket_server():
    """Start the WebSocket server"""
    logger.info(f"Starting WebSocket server on {Config.WEBSOCKET_HOST}:{Config.WEBSOCKET_PORT}")

    async with websockets.serve(
        handle_websocket_client,
        Config.WEBSOCKET_HOST,
        Config.WEBSOCKET_PORT
    ):
        await asyncio.Future()  # Run forever


def main():
    """Entry point for the WebSocket Server (separate from RQ workers)"""
    logger.info("Starting WebSocket Server for Transcription Updates...")
    logger.info("Note: RQ Workers must be started separately with: rq worker")

    try:
        asyncio.run(start_websocket_server())
    except KeyboardInterrupt:
        logger.info("Received interrupt signal, shutting down...")


if __name__ == '__main__':
    main()
