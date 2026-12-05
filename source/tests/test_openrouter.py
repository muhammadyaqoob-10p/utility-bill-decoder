from types import SimpleNamespace

from billdecoder import llm


def test_openai_messages_converts_images_text_and_assistant_blocks():
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "QUJD"}},
                {"type": "text", "text": "Extract this bill."},
            ],
        },
        {"role": "assistant", "content": [SimpleNamespace(type="text", text="{}")]},
        {"role": "user", "content": "Now return only the JSON."},
    ]
    out = llm._openai_messages("SYSTEM", messages)

    assert out[0] == {"role": "system", "content": "SYSTEM"}
    assert out[1]["content"][0] == {"type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}}
    assert out[1]["content"][1] == {"type": "text", "text": "Extract this bill."}
    assert out[2] == {"role": "assistant", "content": "{}"}
    assert out[3] == {"role": "user", "content": "Now return only the JSON."}
