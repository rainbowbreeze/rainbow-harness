"""Unit tests for transcript parsing and sentence-aware chunking."""

from __future__ import annotations

from pathlib import Path

import pytest

from kb_embeddings.chunker import chunk_text
from kb_embeddings.parser import EpisodeParseError, ParserRegistry


SAMPLE_THE_BULL = """** [20261126] 374. È il petrolio che muove i tuoi ETF  per questo oro e bond hanno deluso **

Care amiche e amici di The Bull, oggi parliamo di petrolio e tassi di interesse. Il petrolio sale e con lui benzina, trasporti e bollette, insomma sale l'inflazione. Con l'inflazione che sale, le banche centrali sono portate ad alzare i tassi di interesse. Se un treasury a 10 anni ci dà il 5% teoricamente senza rischi, quanto siamo disposti a pagare oggi gli utili futuri? Meno! Anche l'S&P 500 e i titoli tech risentono del costo del denaro. Iscrivetevi alla newsletter su www.thebull.it/newsletter per approfondire ogni settimana.
"""


def test_star_bracket_parser_real_sample() -> None:
    """Verify exact parsing of the real '** [YYYYMMDD] Title **' format."""
    registry = ParserRegistry()
    ep = registry.parse_text(
        Path("374.txt"),
        SAMPLE_THE_BULL,
        source="the-bull",
    )
    assert ep.source == "the-bull"
    assert ep.episode_date == "2026-11-26"
    # Double spaces in the raw header must be collapsed to a single space.
    assert (
        ep.title
        == "374. È il petrolio che muove i tuoi ETF per questo oro e bond hanno deluso"
    )
    assert ep.text.startswith("Care amiche e amici di The Bull")
    assert "www.thebull.it/newsletter" in ep.text


def test_star_bracket_parser_bom_and_iso_date() -> None:
    """Verify BOM handling and ISO date inside star-bracket header."""
    registry = ParserRegistry()
    raw = "\ufeff** [2025-03-14] Fondo emergenza: quanti mesi? **\n\nContenuto dell'episodio."
    ep = registry.parse_text(Path("ep.txt"), raw, source="the-bull")
    assert ep.episode_date == "2025-03-14"
    assert ep.title == "Fondo emergenza: quanti mesi?"
    assert ep.text == "Contenuto dell'episodio."


def test_parser_rejects_invalid_calendar_date() -> None:
    """Invalid dates like 20261345 must raise EpisodeParseError."""
    registry = ParserRegistry()
    raw = "** [20261345] Titolo non valido **\n\nTesto."
    with pytest.raises(EpisodeParseError):
        registry.parse_text(Path("bad.txt"), raw, source="the-bull")


def test_generic_fallback_parsers() -> None:
    """Verify fallback formats for other podcasts (KV headers and dated filenames)."""
    registry = ParserRegistry()

    kv_raw = "Titolo: BTP Valore conviene davvero?\nData: 2024-05-02\n\nAnalizziamo i rendimenti netti."
    ep_kv = registry.parse_text(Path("btp.txt"), kv_raw, source="altro-podcast")
    assert ep_kv.episode_date == "2024-05-02"
    assert ep_kv.title == "BTP Valore conviene davvero?"
    assert ep_kv.text == "Analizziamo i rendimenti netti."

    fn_raw = "Trascrizione senza intestazione ma con data nel nome file."
    ep_fn = registry.parse_text(
        Path("2023-10-15_etf_obbligazionari.txt"),
        fn_raw,
        source="terzo-podcast",
    )
    assert ep_fn.episode_date == "2023-10-15"
    assert ep_fn.title == "etf obbligazionari"
    assert ep_fn.text == fn_raw


def test_chunker_single_paragraph_no_text_loss_and_overlap() -> None:
    """Ensure a long single-paragraph transcript chunks cleanly with overlap and 100% coverage."""
    sentences = [
        f"Frase numero {idx} sull'allocazione tra ETF azionari, BTP e oro nel portafoglio."
        for idx in range(1, 60)
    ]
    long_transcript = " ".join(sentences)

    chunks = chunk_text(
        long_transcript,
        target_chars=600,
        max_chars=750,
        overlap_chars=120,
    )

    assert len(chunks) >= 5

    # Every chunk's slice must match exact character offsets in the source text.
    for idx, chunk in enumerate(chunks):
        assert chunk.chunk_index == idx
        assert long_transcript[chunk.char_start : chunk.char_end] == chunk.text
        assert len(chunk.text) <= 750

    # Every consecutive pair must overlap (char_start of next < char_end of previous).
    for prev_chunk, next_chunk in zip(chunks, chunks[1:]):
        assert next_chunk.char_start < prev_chunk.char_end
        assert next_chunk.char_start > prev_chunk.char_start

    # Every single sentence must appear intact in at least one chunk (no text lost).
    for sentence in sentences:
        assert any(sentence in c.text for c in chunks), f"Missing sentence: {sentence}"
