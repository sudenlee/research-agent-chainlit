import logging
import json
from typing import List, Dict
from datetime import datetime
from dapr.clients import DaprClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

STATE_STORE_NAME = "research_store"


def init_db():
    """Check Dapr sidecar availability."""
    try:
        with DaprClient() as client:
            client.wait(5)
            logger.info("Dapr sidecar is available.")
    except Exception as e:
        logger.error(f"Error checking Dapr sidecar: {e}")


def add_message(session_id: str, role: str, content: str):
    """Add a message to the history using Dapr State Store."""
    try:
        with DaprClient() as client:
            key = f"conversation:{session_id}"

            item = client.get_state(store_name=STATE_STORE_NAME, key=key)
            history = []
            if item.data:
                history = json.loads(item.data)

            new_message = {
                "role": role,
                "content": content,
                "timestamp": datetime.utcnow().isoformat()
            }
            history.append(new_message)

            if len(history) > 100:
                history = history[-100:]

            client.save_state(
                store_name=STATE_STORE_NAME,
                key=key,
                value=json.dumps(history)
            )
            logger.info(f"Saved message to {key}, total messages: {len(history)}")
    except Exception as e:
        logger.error(f"Error adding message to Dapr state: {e}")


def get_chat_history(session_id: str, limit: int = 50) -> List[Dict[str, str]]:
    """Retrieve chat history for a session from Dapr State Store."""
    try:
        with DaprClient() as client:
            key = f"conversation:{session_id}"
            item = client.get_state(store_name=STATE_STORE_NAME, key=key)

            if not item.data:
                logger.info(f"No history found for {key}")
                return []

            history = json.loads(item.data)

            if len(history) > limit:
                history = history[-limit:]

            return [{"role": msg["role"], "content": msg["content"]} for msg in history]

    except Exception as e:
        logger.error(f"Error retrieving chat history from Dapr: {e}")
        return []


def clear_chat_history(session_id: str) -> bool:
    """Clear chat history for a session."""
    try:
        with DaprClient() as client:
            key = f"conversation:{session_id}"
            client.delete_state(store_name=STATE_STORE_NAME, key=key)
            logger.info(f"Cleared chat history for {session_id}")
            return True
    except Exception as e:
        logger.error(f"Error clearing chat history: {e}")
        return False


init_db()
