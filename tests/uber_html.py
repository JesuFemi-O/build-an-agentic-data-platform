"""Hand-written Uber receipt HTML for the Uber parser tests. It holds no tests.

The HTML copies the text order of each Uber template version, with fake names,
places and amounts.
"""


def _html(*texts: str) -> str:
    cells = "".join(f"<tr><td>{text}</td></tr>" for text in texts)
    head = "<head><style>td {}</style></head>"
    return f"<html>{head}<body><table>{cells}</table></body></html>"


FOOTER = ("My trips", "Privacy", "Terms", "Example B.V.", "1 Test Street")

# Trip receipt in NGN with a Subtotal line, from 2025. No time in the header.
RIDE_NGN_2025 = _html(
    "Total",
    "NGN\xa01,234.56",
    "3 March 2025",
    "Thanks for riding, Test Rider",
    "Total",
    "NGN\xa01,234.56",
    "Trip fare",
    "NGN\xa01,000.00",
    "Subtotal",
    "NGN\xa01,000.00",
    "Booking fee",
    "NGN\xa0234.56",
    "Rounding",
    "-NGN\xa00.00",
    "Payments",
    "Cash",
    "03/03/2025 09:40",
    "NGN\xa01,234.56",
    "Visit the trip page",
    "You rode with Test Driver",
    "10.00 kilometres | 30 minutes",
    "09:10",
    "1 Test Road, Test Estate 100001, Lagos, Nigeria",
    "09:40",
    "2 Fake Avenue, Testville 100002, Lagos, Nigeria",
    *FOOTER,
)

# Trip receipt in NGN with a date and a time in the header.
RIDE_NGN = _html(
    "15 Sept 2025",
    "10:00",
    "15 Sept 2025 , 10:00",
    "Thanks for riding, Test Rider",
    "Total",
    "₦1,234.56",
    "Trip fare",
    "₦1,234.56",
    "Payments",
    "Cash",
    "₦1,234.56",
    "15/09/2025 10:30",
    "Download PDF",
    "Trip details",
    "5.00 kilometres, 20 minutes",
    "10:05",
    "1 Test Road, Test Estate 100001, Lagos, Nigeria",
    "10:30",
    "2 Fake Avenue, Lagos, Nigeria",
    *FOOTER,
)

# Trip receipt with no NGN marker, and a plate line before the pickup time.
RIDE_CAD = _html(
    "10 Oct 2026",
    "08:00",
    "Thanks for riding, Test Rider",
    "Total",
    "CA$12.34",
    "Trip fare",
    "CA$10.00",
    "HST",
    "CA$2.34",
    "Payments",
    "Test Card ••••0000",
    "CA$10.00",
    "10/10/2026 08:30",
    "Test Card ••••0000",
    "CA$2.34",
    "10/10/2026 09:00",
    "Want to switch your payment method?",
    "Trip details",
    "UberX",
    "2.50 kilometres, 15 minutes",
    "License Plate:",
    "TEST000",
    "08:10",
    "1 Test St W, Toronto, ON A1A 1A1, CA",
    "08:30",
    "2 Fake Crt, Toronto, ON B2B 2B2, CA",
    *FOOTER,
)

# The same trip layout after a failed payment.
RIDE_FAILED_PAYMENT = RIDE_CAD.replace(
    "<tr><td>08:00</td></tr>", "<tr><td>21:00</td></tr><tr><td>Failed payment</td></tr>"
)

# Trip receipt that lists a "Base Fare" and its parts, with no "Trip fare" line.
RIDE_BASE_FARE = _html(
    "Jan 5, 2026",
    "7:15 PM",
    "Thanks for riding, Test Rider",
    "Total",
    "NGN\xa04,321.00",
    "Estimated fare: NGN\xa05,000.00",
    "Base Fare",
    "NGN\xa03,000.00",
    "Distance",
    "NGN\xa0800.00",
    "Booking Fee",
    "NGN\xa0521.00",
    "Payments",
    "Cash",
    "NGN\xa04,321.00",
    "Trip details",
    "12.00 kilometers, 1 hours 5 minutes",
    "7:20 PM",
    "1 Test Road, Test Estate, 100001, Lagos, Nigeria",
    *FOOTER,
)

# UK trip in GBP after a tip, with 12-hour times.
RIDE_GBP_TIP = _html(
    "Mar 3, 2026",
    "9:05\u202fPM",
    "Tip",
    "Thanks for tipping, Test Rider",
    "Total",
    "£12.34",
    "Trip fare",
    "£10.00",
    "Tip",
    "£2.34",
    "Payments",
    "Test Card ••••0000 (test ngn)",
    "£10.00",
    "3/3/26 9:40 PM",
    "Test Card ••••0000 (test ngn)",
    "£2.34",
    "Download PDF",
    "Trip details",
    "3.00 miles, 20 minutes",
    "9:10 PM",
    "1 Test Street, Testwick, London, London, England, E1 1AA",
    "9:40 PM",
    "2 Fake Rd, London SE1 1AA, UK",
    *FOOTER,
)

# Uber Eats order receipt.
EATS_CAD = _html(
    "11 Oct 2026",
    "12:00",
    "Tip",
    "Thanks for tipping, Test Rider",
    "Here's your receipt for Test Kitchen.",
    "Total",
    "CA$12.34",
    "Payments",
    "Test Card ••••0000",
    "CA$12.34",
    "Want to switch your payment method?",
    "Order details",
    "Uber Delivery",
    "12:20 - Pick-up",
    "1 Test St, St Testerines, ON A1A 1A1, CA",
    "12:45 - Delivery",
    "2 Fake St, Fakeville, ON B2B 2B2, CA",
    "Order completed",
    *FOOTER,
)

PROMO = _html("Ride for less this week", "Get 20% off", "Book now", *FOOTER)
