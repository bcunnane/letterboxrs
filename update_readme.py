import datetime
import pandas as pd


import requests


def filmids_to_posters(df):
  """Convert film ids to movie posters with automatic URL fallback checking.

  Expects dataframe with columns filmid and slug.
  """
  df['filmid'] = df['filmid'].astype(str)

  posters = []
  for index, row in df.iterrows():
    filmid = row['filmid']
    slug = row['slug']
    id_path = '/'.join(list(filmid))

    # Define common Letterboxd CDN URL variations to test
    potential_urls = [
        # Standard pattern
        f'https://a.ltrbxd.com/resized/film-poster/{id_path}/{filmid}-{slug}-0-1000-0-1500-crop.jpg',
        # Variant with version suffix (e.g., -2) and higher res crop
        f'https://a.ltrbxd.com/resized/film-poster/{id_path}/{filmid}-{slug}-2-0-2000-0-3000-crop.jpg',
        # Variant with high res crop only
        f'https://a.ltrbxd.com/resized/film-poster/{id_path}/{filmid}-{slug}-0-2000-0-3000-crop.jpg',
    ]

    # Find the first working URL
    working_url = potential_urls[0]  # default fallback
    for url in potential_urls:
      try:
        # Use a quick HEAD request to verify the image exists
        response = requests.head(url, timeout=2)
        if response.status_code == 200:
          working_url = url
          break
      except requests.RequestException:
        continue

    # Build the final image tag
    posters.append(
        f"""<img src="{working_url}" alt="{slug}" style="height: 105px; width: auto !important; max-width: none !important;"/>"""
    )

  df['filmid'] = posters
  return df


def main():
  # Import data (using forward slashes for cross-platform/GitHub Actions compatibility)
  ratings = pd.read_csv('data/ratings.csv')
  noms = pd.read_csv('data/noms.csv')
  watchlist = pd.read_csv('data/watchlist.csv')

  # Get filmid for poster
  watchlist['filmid'] = watchlist['data-postered-identifier'].str.extract(
      r'"uid"\s*:\s*"film:([^"]+)"'
  )[0]
  watchlist = watchlist[['slug', 'filmid']]

  # Apply watchlist and nom data to ratings
  ratings = ratings.merge(watchlist, how='inner', on='slug')
  ratings = ratings.merge(noms, how='left', on='slug')

  # Get leaderboard data
  total = ratings.groupby('user')['user'].count()
  total.rename('Total', inplace=True)

  if not noms.empty:
    best_pic = ratings[ratings['best_pic'] == 1].groupby('user')['user'].count()
    oscar_pct = (
        100
        - ratings[ratings['best_pic'].notna()].groupby('user')['user'].count()
        / len(noms)
    )
    best_pic.rename('Best Pics', inplace=True)
    oscar_pct.rename('Oscar %', inplace=True)
    leader = pd.concat([total, best_pic, oscar_pct.astype(int)], axis=1)
  else:
    leader = pd.concat([total], axis=1)

  # Compile leaderboard
  leader = leader.sort_values(by='Total', ascending=False)
  leader.rename_axis('Name', axis=0, inplace=True)
  leader = leader.to_markdown()

  # Compile aggregate movie data
  non_zero_ratings = ratings[ratings['rating'] > 0]
  agg_movie_data = (
      non_zero_ratings.groupby(['slug', 'filmid'])['rating']
      .agg(Std='std', Min='min', Ave='mean', Max='max', Views='count')
      .reset_index()
  )
  agg_movie_data = agg_movie_data[
      agg_movie_data['Views'] > 2
  ]  # must have 3 ratings
  agg_movie_data = filmids_to_posters(agg_movie_data)
  agg_movie_data.rename(columns={'filmid': 'Movie'}, inplace=True)

  # Get best movies
  best_movies = (
      agg_movie_data[agg_movie_data['Ave'] >= 3.0]
      .sort_values(by=['Ave', 'Views'], ascending=False)
      .head(20)
      .assign(
          Max=lambda x: x['Max'].map('{:.1f}'.format),
          Ave=lambda x: x['Ave'].map('{:.1f}'.format),
          Min=lambda x: x['Min'].map('{:.1f}'.format),
          Views=lambda x: x['Views'].astype(int),
      )[['Movie', 'Max', 'Ave', 'Min', 'Views']]
      .T
  )
  best_movies.columns = [''] * len(best_movies.columns)
  best_movies = best_movies.to_markdown()

  # Get worst movies
  worst_movies = (
      agg_movie_data[agg_movie_data['Ave'] < 3.0]
      .sort_values(by=['Ave', 'Views'], ascending=True)
      .head(20)
      .assign(
          Max=lambda x: x['Max'].map('{:.1f}'.format),
          Ave=lambda x: x['Ave'].map('{:.1f}'.format),
          Min=lambda x: x['Min'].map('{:.1f}'.format),
          Views=lambda x: x['Views'].astype(int),
      )[['Movie', 'Max', 'Ave', 'Min', 'Views']]
      .T
  )
  worst_movies.columns = [''] * len(worst_movies.columns)
  worst_movies = worst_movies.to_markdown()

  # Get controversial movies
  controversial = (
      agg_movie_data[agg_movie_data['Std'] >= 0.75]
      .sort_values(by='Std', ascending=False)
      .head(20)
      .assign(
          Max=lambda x: x['Max'].map('{:.1f}'.format),
          Ave=lambda x: x['Ave'].map('{:.1f}'.format),
          Min=lambda x: x['Min'].map('{:.1f}'.format),
          Views=lambda x: x['Views'].astype(int),
      )[['Movie', 'Max', 'Ave', 'Min', 'Views']]
      .T
  )
  controversial.columns = [''] * len(controversial.columns)
  controversial = controversial.to_markdown()

  # Compile harshest critics data
  critics = (
      non_zero_ratings.groupby('user')['rating']
      .agg(
          Ave='mean',
          Min='min',
      )
      .reset_index()
      .sort_values(by=['Ave', 'Min'])
  )
  critics.rename(columns={'user': 'Name'}, inplace=True)
  critics = critics.to_markdown(index=False, floatfmt='.2f')

  # Get watched
  watched = ''
  watched = ratings[['user', 'slug', 'rating']].copy()
  watched.rename(
      columns={'user': 'Name', 'slug': 'Movie', 'rating': 'Rating'}, inplace=True
  )
  watched['Rating'] = watched['Rating'].astype(str)

  # Remove 0 ratings aka "watched" moves
  watched.loc[watched['Rating'] == '0.0', 'Rating'] = 'X'

  # Create pivot table
  watched = watched.pivot(index='Movie', columns='Name', values='Rating')
  watched = watched.fillna('')

  # Split table into groups of n movies
  n = 8
  watched = [
      watched.iloc[i : i + n].to_markdown(floatfmt='.1f')
      for i in range(0, watched.shape[0], n)
  ]

  # Join the watched tables
  watched_html = '\n\n</div>\n\n<div style="overflow-x: auto; -webkit-overflow-scrolling: touch; margin-bottom: 20px;">\n\n'.join(
      watched
  )

  # Update README.md
  output = f"""Aggregate Letterboxd movie ratings for 2027! <br />
Last updated on {datetime.datetime.now().strftime('%a %b %d at %I:%M %p')} <br />
Watchlist can be found [here](https://letterboxd.com/_branzino/list/movie-szn-2027/)

## Leaderboard :trophy:
{leader}

## Loved Movies :heart:
*Swipe to see more →*

<div style="overflow-x: auto; -webkit-overflow-scrolling: touch; margin-bottom: 20px;">

{best_movies}

</div>

## Unloved Movies :broken_heart:
*Swipe to see more →*

<div style="overflow-x: auto; -webkit-overflow-scrolling: touch; margin-bottom: 20px;">

{worst_movies}

</div>

## Controversial Movies :hot_pepper:
*Swipe to see more →*

<div style="overflow-x: auto; -webkit-overflow-scrolling: touch; margin-bottom: 20px;">

{controversial}

</div>

## Harshest Critic :thumbsdown:
{critics}

## All Watched :movie_camera:
<div style="overflow-x: auto; -webkit-overflow-scrolling: touch; margin-bottom: 20px;">

{watched_html}

</div>

"""

  with open('README.md', 'w', encoding='utf-8') as f:
    f.write(output)


if __name__ == '__main__':
  main()