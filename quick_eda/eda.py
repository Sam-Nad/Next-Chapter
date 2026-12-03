"""Small, reproducible EDA. Run: python quick_eda/eda.py"""
import csv
from collections import Counter
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = HERE.parent / 'data_raw'
TABLES = HERE / 'tables'
PLOTS = HERE / 'plots'


def save_table(name, columns, rows):
    with (TABLES / name).open('w', encoding='utf-8', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(columns)
        writer.writerows(rows)


def bar_chart(name, title, subtitle, labels, values, colors=None):
    """Horizontal SVG bar plot. Values use a linear axis starting at zero."""
    left, right, top, row_height = 430, 940, 115, 44
    height = top + len(labels)*row_height + 75
    maximum = max(values, default=1) or 1
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="{height}" viewBox="0 0 1100 {height}">',
        '<rect width="100%" height="100%" fill="#f7f9fc"/>',
        '<g font-family="Segoe UI,Arial,sans-serif" fill="#172b4d">',
        f'<text x="32" y="42" font-size="25" font-weight="600">{escape(title)}</text>',
        f'<text x="32" y="73" font-size="14" fill="#52637a">{escape(subtitle)}</text>']
    for tick in range(5):
        value = maximum*tick/4
        x = left + (right-left)*tick/4
        parts += [f'<line x1="{x}" x2="{x}" y1="{top-12}" y2="{height-60}" stroke="#dfe5ee"/>',
                  f'<text x="{x}" y="{height-35}" font-size="12" text-anchor="middle">{value:,.0f}</text>']
    for i, (label, value) in enumerate(zip(labels, values)):
        y = top+i*row_height
        color = colors[i] if colors else '#3066be'
        short = label if len(label) <= 49 else label[:46]+'…'
        parts += [f'<text x="{left-15}" y="{y+20}" font-size="14" text-anchor="end"><title>{escape(label)}</title>{escape(short)}</text>',
                  f'<rect x="{left}" y="{y}" width="{(right-left)*value/maximum:.2f}" height="29" rx="4" fill="{color}"/>',
                  f'<text x="{left+(right-left)*value/maximum+10:.2f}" y="{y+20}" font-size="13">{value:,}</text>']
    parts += [f'<text x="{(left+right)/2}" y="{height-9}" font-size="12" text-anchor="middle">Number of rating records</text>', '</g></svg>']
    (PLOTS / name).write_text('\n'.join(parts), encoding='utf-8')


def main():
    TABLES.mkdir(exist_ok=True)
    PLOTS.mkdir(exist_ok=True)
    overview, distribution, book_counts = [], Counter(), Counter()
    metadata = {}

    # Count original rows: no filtering, cleaning, or deduplication.
    for filename in ['Books.csv', 'Users.csv', 'Ratings.csv']:
        if filename == 'Users.csv' and not (RAW / filename).is_file():
            continue
        with (RAW / filename).open(encoding='utf-8-sig', newline='') as file:
            reader = csv.DictReader(file)
            count = 0
            for row in reader:
                count += 1
                if filename == 'Books.csv':
                    metadata.setdefault(row['ISBN'], (row['Book-Title'], row['Book-Author']))
                elif filename == 'Ratings.csv':
                    rating = int(row['Book-Rating'])
                    distribution[rating] += 1
                    if rating > 0:
                        book_counts[row['ISBN']] += 1
            overview.append([filename, count, len(reader.fieldnames), ', '.join(reader.fieldnames)])

    total = sum(distribution.values())
    explicit = total-distribution[0]
    rating_rows = [[r, distribution[r], distribution[r]/total,
                    'Implicit interaction' if r == 0 else 'Explicit rating'] for r in range(11)]
    save_table('dataset_overview.csv', ['file', 'rows', 'column_count', 'columns'], overview)
    save_table('rating_distribution.csv', ['rating', 'records', 'share_of_all_records', 'type'], rating_rows)
    save_table('interaction_types.csv', ['type', 'records', 'share_of_all_records'], [
        ['Implicit (0)', distribution[0], distribution[0]/total],
        ['Explicit (1–10)', explicit, explicit/total]])

    # Count ISBNs, not works: editions are intentionally kept separate.
    top = sorted(book_counts.items(), key=lambda pair: (-pair[1], pair[0]))[:10]
    top_rows = [[isbn, *metadata.get(isbn, ('Metadata unavailable', '')), n] for isbn, n in top]
    save_table('most_rated_books.csv', ['isbn', 'title', 'author', 'explicit_rating_records'], top_rows)
    bar_chart('rating_distribution.svg', 'Rating distribution',
        'All raw rating records. Zero is an interaction without an explicit opinion.',
        [str(r) for r in range(11)], [distribution[r] for r in range(11)],
        ['#97a6ba']+['#3066be']*10)
    bar_chart('interaction_types.svg', 'Explicit ratings and implicit interactions',
        f'{total:,} total records; {explicit/total:.1%} contain an explicit rating.',
        ['Implicit (0)', 'Explicit (1–10)'], [distribution[0], explicit], ['#97a6ba', '#3066be'])
    bar_chart('most_rated_books.svg', 'Books with the most explicit ratings',
        'Top 10 ISBNs by number of ratings from 1 to 10. Editions remain separate.',
        [f'{row[1]} [{row[0]}]' for row in top_rows], [row[3] for row in top_rows])
    assert sum(distribution.values()) == next(row[1] for row in overview if row[0] == 'Ratings.csv')
    print(f'Saved 4 tables and 3 SVG plots in {HERE}')
    print(f'{total:,} rating records: {explicit:,} explicit and {distribution[0]:,} implicit.')


if __name__ == '__main__':
    main()
