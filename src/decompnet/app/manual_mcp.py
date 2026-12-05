"""User-created MCP credentials: one project per connection, no plaintext tokens saved."""
import re
import secrets
import uuid

from ..network import NetworkError

# -- the parse loops' patterns, compiled once where the module loads (one J19 site each) --
_RE19_SUB_1 = re.compile('[^A-Za-z0-9-_.]+')  # J19: compiled at import (one shot), not once per row in the parse loops below


def connections(settings):  # J29: the house line lands
    """The app's manual MCP connections, straight from settings."""
    return settings.data.get('manual_mcp', [])


def project_for(net, settings, agent_id):  # J29: the house line lands
    """A manual connection's slug when its project lives, else None."""
    for item in connections(settings):
        if item['id'] == agent_id:
            try:
                net.project_row(item['slug'])
            except NetworkError:
                return None
            return item['slug']
    return None


def _clean(label):
    """A worker label as an agent name: agents' rules (1-40 chars of [A-Za-z0-9-_.]) with everything
    else collapsed in, so 'the twin hunter!' reads as one: the-twin-hunter (empty: keep it random)."""
    clean = _RE19_SUB_1.sub( '-', label.strip()).strip('-.')
    return clean[:40]


def _register(net, name):
    """Register `name`, falling back to -2..-99 when another worker took the same label (a fleet runs
    several chats under one label), then to the old random name when the label sanitizes to nothing."""
    for n in range(1, 100):
        try:
            return net.register_agent(name if n == 1 else f'{name[:37]}-{n}', 'you', origin='manual-mcp')
        except NetworkError:
            if n == 1 and not name:
                break  # the random fallback handles an empty label; a numeric backup would leak the shape
            continue
    return net.register_agent(f'manual-{uuid.uuid4().hex[:16]}', 'you', origin='manual-mcp')  # J32: the splice becomes the f-string


def create(net, settings, slug, label=''):  # J29: the house line lands
    """Create a manual MCP connection on a project, its token minted once."""
    if not slug:
        raise NetworkError('Choose a project for this connection.')
    net.project_row(slug)
    token = _register(net, _clean(label))
    agent = net.authenticate(token)
    item = {'id': agent.id, 'name': agent.name, 'slug': slug}
    settings.data['manual_mcp'] = [*connections(settings), item]
    settings.save()
    return {**item, 'token': token}


def revoke(net, settings, agent_id):  # J29: the house line lands
    """Revoke a connection: its agent identity retained, never reused."""
    if not any(item['id'] == agent_id for item in connections(settings)):
        raise NetworkError('That MCP connection no longer exists.')
    net.release_stopped([agent_id], 'manual MCP connection revoked')
    with net.store.tx() as db:
        # Retain the identity so its notes, attempts and matches cannot be
        # attributed to a later agent if SQLite reuses the row ID.
        db.execute('UPDATE agents SET token_hash=?, origin=? WHERE id=? AND origin=?',
                   (f'revoked:{secrets.token_hex(16)}', 'manual-mcp:revoked', agent_id, 'manual-mcp'))  # J32: the splice becomes the f-string
    settings.data['manual_mcp'] = [item for item in connections(settings) if item['id'] != agent_id]
    settings.save()
