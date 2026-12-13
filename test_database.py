
from database import (
    add_phone_number,
    list_phone_numbers,
    get_eligible_numbers
)

# Add a simulated phone number
add_phone_number("SIMULATED-001")

# Show all phone numbers
print("\nAll phone numbers:")
for person in list_phone_numbers():
    print(person)

# Show eligible numbers
print("\nEligible numbers:")
for person in get_eligible_numbers():
    print(person)
