"""
Vercel Serverless Entrypoint for FastAPI
"""
import sys
import os

# Pastikan root direktori masuk ke sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import app
