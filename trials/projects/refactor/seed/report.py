def monthly(rows):
    subtotal = sum(amount for _, amount in rows)
    tax = subtotal * 0.08
    total = round(subtotal + tax, 2)
    print(f'Monthly subtotal: {subtotal:.2f}')
    print(f'Tax (8%): {tax:.2f}')
    print(f'Monthly total: {total:.2f}')


def yearly(rows):
    subtotal = sum(amount for _, amount in rows)
    tax = subtotal * 0.08
    total = round(subtotal + tax, 2)
    print(f'Yearly subtotal: {subtotal:.2f}')
    print(f'Tax (8%): {tax:.2f}')
    print(f'Yearly total: {total:.2f}')


if __name__ == '__main__':
    sample = [('rent', 1200.0), ('power', 80.5)]
    monthly(sample)
    yearly(sample)
