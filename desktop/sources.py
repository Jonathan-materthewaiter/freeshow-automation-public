"""Per-source profiles, preserving the original Beta key and cache paths."""
from backend.github_beta import scoped_directory, prepare_read_key


class Profiles:
    def __init__(self, settings):
        self.repos = {'beta': settings.get('beta_repo', settings.get('repository', '')),
                      'production': settings.get('production_repo', '')}
        self.locations = {'beta': settings.get('beta_locations', settings.get('locations', []) if 'repository' in settings else []),
                          'production': settings.get('production_locations', [])}
        for source in self.repos:
            if not isinstance(self.repos[source], str):
                self.repos[source] = ''
            if not isinstance(self.locations[source], list):
                self.locations[source] = []
        if self.repos['production'].casefold() == self.repos['beta'].casefold():
            self.repos['production'] = ''
        self.active = settings.get('source', 'beta' if self.repos['beta'] else 'production')
        if self.active not in self.repos:
            self.active = 'production'

    def settings(self):
        return {'source': self.active, 'beta_repo': self.repos['beta'], 'beta_locations': self.locations['beta'],
                'production_repo': self.repos['production'], 'production_locations': self.locations['production']}

    def cache_path(self, data):
        return scoped_directory(data / 'cache' / ('github-' + self.active), self.repos[self.active])

    def key(self, data, name):
        other = 'beta' if self.active == 'production' else 'production'
        if name.casefold() == self.repos[other].casefold():
            raise ValueError('Bitte für Produktion und Beta getrennte Repositorys verwenden.')
        base = data / 'keys'
        if self.active == 'production':
            base = base / 'production'
        return prepare_read_key(base, name, self.active)
