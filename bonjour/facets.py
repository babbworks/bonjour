"""Versioned facet policy, independent of Stream legality or grants."""
import hashlib
import json
from pathlib import Path

TOPICS = 'stream bonjour assemble genero reader writer questions logger registry identity authority accounting factory-math manufacturing machine-shop heavymap make dispatch returns digests review join publishing filing tracking site babb-home telecomms telux outstack security privacy legal finance operations research design product infrastructure agents claude codex muse niagara ontario new-york industrial-art training peer-education'.split()
SERVICES = 'questions logger registry reader writer genero dispatch returns review publishing filing tracking accounting heavymap make'.split()
SEED = {'topic': TOPICS, 'service': SERVICES, 'sensitivity': ['private', 'internal', 'public']}


def digest(path):
    return 'sha256:' + hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_vocabulary(vocab, parent=None):
    if not isinstance(vocab, dict) or set(vocab) != {'id', 'version', 'facets', 'assertors'}:
        raise ValueError('invalid vocabulary fields')
    if not all(isinstance(vocab[k], str) and vocab[k] for k in ('id', 'version')):
        raise ValueError('vocabulary id and version required')
    if not isinstance(vocab['assertors'], list) or not vocab['assertors'] or any(not isinstance(a, str) or not a for a in vocab['assertors']):
        raise ValueError('assertors required')
    facets = vocab['facets']
    if not isinstance(facets, dict) or set(facets) != set(SEED):
        raise ValueError('exact topic, service, sensitivity facets required')
    for kind, spec in facets.items():
        if not isinstance(spec, dict) or set(spec) != {'values', 'cardinality'} or spec['cardinality'] != ('one' if kind == 'sensitivity' else 'many'):
            raise ValueError('invalid facet declaration')
        values = spec['values']
        if not isinstance(values, list) or not values or any(not isinstance(v, str) or not v for v in values) or len(values) != len(set(values)):
            raise ValueError('invalid facet values')
        if parent is not None and not set(values) <= set(parent['facets'][kind]['values']):
            raise ValueError('child vocabulary may only narrow')
    if parent is not None and not set(vocab['assertors']) <= set(parent['assertors']):
        raise ValueError('child assertors may only narrow')
    return vocab


def plan(vocab, facets, capture_state):
    validate_vocabulary(vocab)
    if not isinstance(facets, list) or len(facets) > 32:
        raise ValueError('invalid facets')
    seen, result = set(), []
    for index, facet in enumerate(facets):
        reason = None
        if not isinstance(facet, dict) or set(facet) != {'kind', 'value', 'assertor'} or not all(isinstance(v, str) for v in facet.values()): reason = 'invalid_shape'
        elif facet['kind'] not in vocab['facets']: reason = 'undeclared_kind'
        elif facet['value'] not in vocab['facets'][facet['kind']]['values']: reason = 'undeclared_value'
        elif facet['assertor'] not in vocab['assertors']: reason = 'undeclared_assertor'
        elif (facet['kind'], facet['value']) in seen: reason = 'duplicate'
        elif facet['kind'] == 'sensitivity' and any(k == 'sensitivity' for k, _ in seen): reason = 'cardinality'
        if reason: result.append({'index': index, 'status': 'refused', 'reason': reason})
        elif capture_state != 'accepted_record_only': result.append({'index': index, 'status': 'not_attempted', 'reason': 'capture_not_accepted'})
        else:
            seen.add((facet['kind'], facet['value']))
            result.append({'index': index, 'status': 'unmapped', 'reason': 'facet_bridge_not_declared'})
    return {'status': 'partial' if result else capture_state, 'capture': capture_state, 'facets': result, 'atomic': False}


def load_pinned(path, expected_hash):
    actual = digest(path)
    if actual != expected_hash:
        raise ValueError('facet vocabulary hash mismatch')
    return validate_vocabulary(json.loads(Path(path).read_text(encoding='utf-8')))


def decode_frame(raw, vocab, expected_id, expected_version, expected_hash, vocab_path):
    """Validate the frame without submitting capture or inferring an act verdict."""
    import base64
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result: raise ValueError('duplicate JSON member')
            result[key] = value
        return result
    if not isinstance(raw, bytes) or not raw or len(raw) > 2 * 1024 * 1024:
        raise ValueError('invalid frame size')
    frame = json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
                       parse_constant=lambda _: (_ for _ in ()).throw(ValueError('invalid JSON constant')))
    if not isinstance(frame, dict) or set(frame) != {'format', 'atomic', 'capture', 'facets', 'sector_profile'}:
        raise ValueError('invalid frame fields')
    if frame['format'] != 'bonjour.frame/v1' or frame['atomic'] is not False:
        raise ValueError('unsupported frame format or atomic mode')
    profile = frame['sector_profile']
    if not isinstance(profile, dict) or set(profile) != {'vocabulary_id', 'vocabulary_version', 'vocabulary_hash'}:
        raise ValueError('invalid sector_profile')
    if profile != {'vocabulary_id': expected_id, 'vocabulary_version': expected_version, 'vocabulary_hash': expected_hash}:
        raise ValueError('sector_profile pin mismatch')
    pinned = load_pinned(vocab_path, expected_hash)
    if pinned != vocab or vocab['id'] != expected_id or vocab['version'] != expected_version:
        raise ValueError('vocabulary identity mismatch')
    capture = frame['capture']
    if not isinstance(capture, dict) or set(capture) != {'request_id', 'original_base64', 'sensitivity'}:
        raise ValueError('invalid capture fields')
    if not isinstance(capture['request_id'], str) or not capture['request_id']:
        raise ValueError('request id required')
    if capture['sensitivity'] not in ('private', 'internal', 'public'):
        raise ValueError('invalid sensitivity')
    if not isinstance(capture['original_base64'], str): raise ValueError('invalid original')
    body = base64.b64decode(capture['original_base64'], validate=True)
    if not body or len(body) > 1024 * 1024 or base64.b64encode(body).decode('ascii') != capture['original_base64']:
        raise ValueError('invalid original')
    if not isinstance(frame['facets'], list) or len(frame['facets']) > 32:
        raise ValueError('invalid facets')
    for entry in frame['facets']:
        if isinstance(entry, dict) and entry.get('kind') == 'sensitivity' and entry.get('value') != capture['sensitivity']:
            raise ValueError('sensitivity facet conflicts with envelope')
    return frame
