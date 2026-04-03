#!/bin/bash

# Start Node API in background
node src/app.js &

# Start python telegram bot
python3 bot.py
