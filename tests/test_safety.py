import pytest

from memoryforge.safety import MARK, contains_secret, redact

# Fake values only. Each has the shape of a real credential. The prefixes
# are split so secret scanners do not flag this file.
SECRETS = [
    ("env style", "OPENAI_API_KEY=" + "sk-" + "proj-abcDEF1234567890abcdef", "abcDEF1234567890"),
    ("openai project key", "key " + "sk-" + "proj-abcDEF1234567890abcdefXYZ", "abcDEF1234567890"),
    ("anthropic", "sk-" + "ant-api03-abcdefghijklmnop1234", "abcdefghijklmnop"),
    ("aws", "AWS " + "AKIA" + "IOSFODNN7EXAMPLE", "IOSFODNN7EXAMPLE"),
    ("slack", "xo" + "xb-123456789012-abcdefghijkl", "123456789012"),
    ("github oauth", "gh" + "o_abcdefghijklmnopqrstuvwx1234", "abcdefghijklmnopqrst"),
    ("github pat", "gh" + "p_abcdefghijklmnopqrstuvwx1234", "abcdefghijklmnopqrst"),
    ("fine-grained pat", "github" + "_pat_11ABCDEFG0123456789_abcdefghijkl", "11ABCDEFG0123456789"),
    ("gitlab", "gl" + "pat-abcdefghij1234567890", "abcdefghij1234567890"),
    ("stripe", "sk" + "_live_51Habcdefghijklmnop", "51Habcdefghijklmnop"),
    ("google", "AI" + "zaSyA1234567890abcdefghijklmnopqrstuv", "SyA1234567890"),
    ("hugging face", "hf" + "_abcdefghijklmnopqrstuvwxyzABCD", "abcdefghijklmnopqrstuvwxyz"),
    ("npm", "npm" + "_abcdefghijklmnopqrstuvwxyz0123456789", "abcdefghijklmnopqrstuvwxyz"),
    ("xai", "xa" + "i-abcdefghij1234567890", "abcdefghij1234567890"),
    (
        "jwt",
        "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0." + "dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
        "dozjgNryP4J3jVmNHl0w5N",
    ),
    ("url credentials", "https://user:hunter2secret@github.com/x/y.git", "hunter2secret"),
    ("colon assignment", "DB_PASSWORD: hunter2", "hunter2"),
    ("json field", '{"api_key": "abc123secretvalue"}', "abc123secretvalue"),
    ("bearer header", "Authorization: " + "Bearer " + "abcdefghijklmnopqrstuvwxyz", "abcdefghijklmnopqrstuvwxyz"),
    (
        "private key",
        "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIEabc\n-----END RSA " + "PRIVATE KEY-----",
        "MIIEabc",
    ),
]


@pytest.mark.parametrize(("label", "text", "secret"), SECRETS, ids=[row[0] for row in SECRETS])
def test_known_credential_shapes_are_redacted(label, text, secret):
    cleaned = redact(text)
    assert secret not in cleaned, label
    assert MARK in cleaned
    assert contains_secret(text)


@pytest.mark.parametrize(
    "text",
    [
        "The token budget is 4000 tokens.",
        "Prefer pnpm over npm in every JavaScript project.",
        "Use git@github.com:owner/repo.git as origin.",
        "Docs live at https://github.com/pierelucas/MemoryForge.",
        "The password manager is 1Password.",
        "tokenizer = unicode61",
        "Model id deepseek-flash, task-runner stays.",
    ],
)
def test_ordinary_notes_stay_verbatim(text):
    assert redact(text) == text
    assert not contains_secret(text)


def test_redaction_keeps_the_name_so_the_note_stays_useful():
    assert redact("OPENAI_API_KEY=" + "sk-" + "proj-abcDEF1234567890abcdef") == "OPENAI_API_KEY=[redacted]"
    assert redact("https://user:hunter2secret@example.com/x") == "https://user:[redacted]@example.com/x"


def test_redaction_is_idempotent():
    once = redact("token: abcdefghijklmnop and " + "sk-" + "proj-abcDEF1234567890abcdef")
    assert redact(once) == once
