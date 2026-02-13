"""Pipecat Bot Runner - HTTP API for spawning bots.

This module provides a FastAPI HTTP server that spawns Pipecat bots
into Daily audio rooms. It follows the Pipecat deployment pattern.

Start the server:
    python bot_runner.py --port 7860

Test with curl:
    curl -X POST http://localhost:7860/start_bot -H "Content-Type: application/json" -d '{}'
"""

import argparse
import os
import subprocess

import aiohttp
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pipecat.transports.services.helpers.daily_rest import (
    DailyRESTHelper,
    DailyRoomObject,
    DailyRoomParams,
    DailyRoomProperties,
)

load_dotenv(override=True)

# ------------ Configuration ------------ #

MAX_SESSION_TIME = 60 * 60  # 1 hour

REQUIRED_ENV_VARS = [
    "DAILY_API_KEY",
    "OPENAI_API_KEY",
    "ELEVENLABS_API_KEY",
]

# ----------------- API ----------------- #

app = FastAPI(
    title="Pipecat Bot Runner",
    description="HTTP API for spawning Pipecat voice AI bots into Daily rooms",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy"}


@app.post("/start_bot")
async def start_bot(request: Request) -> JSONResponse:
    """Start a bot in a Daily room.
    
    Request body (optional):
        - room_url: str - Join an existing room instead of creating a new one
    
    Returns:
        - room_url: str - The Daily room URL
        - token: str - Token for user to join the room
    """
    # Parse request body
    room_url = None
    try:
        data = await request.json()
        room_url = data.get("room_url")
    except Exception:
        pass  # No body or invalid JSON is fine

    async with aiohttp.ClientSession() as session:
        daily_rest_helper = DailyRESTHelper(
            daily_api_key=os.getenv("DAILY_API_KEY", ""),
            daily_api_url=os.getenv("DAILY_API_URL", "https://api.daily.co/v1"),
            aiohttp_session=session,
        )

        # Create a new room if not provided
        if not room_url:
            try:
                params = DailyRoomParams(
                    properties=DailyRoomProperties(
                        exp=MAX_SESSION_TIME,
                        enable_chat=True,
                        enable_emoji_reactions=True,
                        eject_at_room_exp=True,
                        enable_prejoin_ui=True,
                    )
                )
                room: DailyRoomObject = await daily_rest_helper.create_room(params=params)
                room_url = room.url
            except Exception as e:
                raise HTTPException(
                    status_code=500,
                    detail=f"Unable to create room: {e}",
                )

        # Generate token for the bot to join
        try:
            bot_token = await daily_rest_helper.get_token(room_url, MAX_SESSION_TIME)
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to get bot token: {e}",
            )

        if not room_url or not bot_token:
            raise HTTPException(
                status_code=500,
                detail="Failed to get room URL or token",
            )

        # Start the bot as a subprocess
        try:
            subprocess.Popen(
                [f"python3 -m bot -u {room_url} -t {bot_token}"],
                shell=True,
                bufsize=1,
                cwd=os.path.dirname(os.path.abspath(__file__)),
            )
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to start bot subprocess: {e}",
            )

        # Generate token for the user to join
        try:
            user_token = await daily_rest_helper.get_token(room_url, MAX_SESSION_TIME)
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to get user token: {e}",
            )

    return JSONResponse({
        "room_url": room_url,
        "token": user_token,
    })


# ----------------- Main ----------------- #

if __name__ == "__main__":
    # Check for required environment variables
    missing_vars = [var for var in REQUIRED_ENV_VARS if var not in os.environ]
    if missing_vars:
        raise Exception(f"Missing environment variables: {', '.join(missing_vars)}")

    parser = argparse.ArgumentParser(description="Pipecat Bot Runner")
    parser.add_argument(
        "--host",
        type=str,
        default=os.getenv("HOST", "0.0.0.0"),
        help="Host address",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("PORT", 7860)),
        help="Port number",
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        default=False,
        help="Reload code on change",
    )
    config = parser.parse_args()

    try:
        import uvicorn

        uvicorn.run(
            "bot_runner:app",
            host=config.host,
            port=config.port,
            reload=config.reload,
        )
    except KeyboardInterrupt:
        print("Pipecat runner shutting down...")
