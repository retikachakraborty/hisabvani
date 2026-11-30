"""Deterministic test configuration: voice tests exercise the local fallback.

Tests must never make network calls with a developer's local API key.
"""
import os

os.environ["GROQ_API_KEY"] = ""
os.environ["AUTO_SEED_DEMO"] = "false"
