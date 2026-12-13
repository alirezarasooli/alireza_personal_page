
from conversation import CarPreferenceConversation


conversation = CarPreferenceConversation(
    phone_number="SIMULATED-TEXT-001"
)

# Start conversation
print("\n--- Conversation started ---")

opening = conversation.start()
print("Agent:", opening)


# Continue until user ends the conversation
while True:

    user_text = input("\nPerson: ").strip()

    if user_text.lower() == "/end":
        print("\nConversation ended.")
        break

    try:
        answer = conversation.reply(user_text)
        print("\nAgent:", answer)

    except Exception as error:
        print("Error:", type(error).__name__, error)
        break


# Show the complete conversation
print("\n--- Full Transcript ---")
print(conversation.get_transcript())


# Extract intent from the entire conversation
try:
    print("\n--- Extracting Car Preference ---")

    intent = conversation.extract_intent()

    print("Extracted Intent:")

    import json
    print(json.dumps(intent, ensure_ascii=False, indent=4))

except Exception as error:
    print("Extraction failed:", type(error).__name__, error)
