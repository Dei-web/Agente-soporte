"""Unit tests for :mod:`domain.conversation`."""

from __future__ import annotations

from models import (
    ConversationMessage,
    format_conversation,
)


class TestFormatConversation:
    def test_single_agent_message(self) -> None:
        msgs = [
            ConversationMessage(
                incoming=False,
                from_email="ag@domotes.com",
                to_emails=("cliente@example.com",),
                body_text="Hola, estamos revisando.",
            ),
        ]
        out = format_conversation(msgs)
        expected = (
            "{\n"
            '- Ag (de: ag@domotes.com \u2192 para: cliente@example.com): '
            '"Hola, estamos revisando."'
            "\n}"
        )
        assert out == expected

    def test_single_client_message(self) -> None:
        msgs = [
            ConversationMessage(
                incoming=True,
                from_email="cli@example.com",
                to_emails=("ag@domotes.com",),
                body_text="Sigo con el problema",
            ),
        ]
        out = format_conversation(msgs)
        assert "- Cliente (de: cli@example.com" in out
        assert "\u2192 para: ag@domotes.com" in out
        assert '"Sigo con el problema"' in out

    def test_multiple_messages_joined_with_double_newline(self) -> None:
        msgs = [
            ConversationMessage(
                incoming=False, from_email="a@x", to_emails=("b@y",), body_text="uno"
            ),
            ConversationMessage(
                incoming=True, from_email="b@y", to_emails=("a@x",), body_text="dos"
            ),
        ]
        out = format_conversation(msgs)
        # Body separator is exactly "\n\n" between messages.
        inner = out.removeprefix("{\n").removesuffix("\n}")
        assert inner.count("\n\n") == 1
        assert inner.split("\n\n")[0].startswith("- Ag")
        assert inner.split("\n\n")[1].startswith("- Cliente")

    def test_multiple_recipients_comma_joined(self) -> None:
        msg = ConversationMessage(
            incoming=False,
            from_email="ag@x",
            to_emails=("a@y", "b@y", "c@y"),
            body_text="hola",
        )
        out = format_conversation([msg])
        assert "para: a@y, b@y, c@y" in out

    def test_body_text_trimmed(self) -> None:
        msg = ConversationMessage(
            incoming=False,
            from_email="ag@x",
            to_emails=("b@y",),
            body_text="   con espacios   \n\n",
        )
        out = format_conversation([msg])
        assert '"con espacios"' in out
        assert '"   con espacios' not in out

    def test_empty_conversation_returns_brace_wrapper(self) -> None:
        assert format_conversation([]) == "{\n\n}"

    def test_empty_from_email_renders_as_empty(self) -> None:
        msg = ConversationMessage(
            incoming=False, from_email="", to_emails=("b@y",), body_text="x"
        )
        out = format_conversation([msg])
        assert "(de:  \u2192 para: b@y)" in out

    def test_empty_to_emails_renders_as_empty(self) -> None:
        msg = ConversationMessage(
            incoming=True, from_email="a@x", to_emails=(), body_text="x"
        )
        out = format_conversation([msg])
        assert "para: )" in out
