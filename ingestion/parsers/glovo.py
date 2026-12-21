"""Parsers for glovo receipt emails. One function per template version (ADR 0030)."""

from ingestion.parsers.receipt import Parser

PARSERS: list[Parser] = []
