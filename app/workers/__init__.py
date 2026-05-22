"""Celery worker package for the Presentation AI Analyzer.

Workers:
- orchestrator: coordinates the full analysis pipeline
- monitor: periodic job that detects and fails stale analyses
"""
