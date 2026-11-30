"""Minimal file-first CLI, with a stable JSON envelope."""
import argparse
import json
from pathlib import Path
import sys

from catalog import ingest_sources
from context import build_context
from coverage import compute_coverage, record_skip
from errors import WikiError
from search import query_files
from validation import check_files
from workspace import inside_root
import workflows

VERSION = '1.0.0'


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise WikiError('E_USAGE', message, 'run wiki.py --help', 2)


def build_parser():
    common = Parser(add_help=False)
    common.add_argument('--root')
    common.add_argument('--json', action='store_true')
    parser = Parser(prog='wiki.py', description='File-first document wiki')
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ['status', 'context', 'check', 'version']:
        sub.add_parser(command, parents=[common])
    ingest = sub.add_parser('ingest', parents=[common])
    ingest.add_argument('--only', action='append')
    ingest.add_argument('--force', action='store_true')
    ingest.add_argument('--dry-run', action='store_true')
    query = sub.add_parser('query', parents=[common])
    query.add_argument('text', nargs='*')
    query.add_argument('--page')
    query.add_argument('--limit', type=int, default=5)
    skip = sub.add_parser('skip', parents=[common])
    skip.add_argument('key')
    skip.add_argument('--raw-digest', required=True)
    skip.add_argument('--reason', required=True)
    workflow = sub.add_parser('workflow')
    commands = workflow.add_subparsers(dest='workflow_command', required=True)
    commands.add_parser('list', parents=[common])
    search = commands.add_parser('search', parents=[common])
    search.add_argument('text', nargs='*')
    search.add_argument('--limit', type=int, default=5)
    load = commands.add_parser('load', parents=[common])
    load.add_argument('id')
    return parser


def dispatch(args, root):
    command = args.command
    if command == 'version':
        return {'version': VERSION}, True
    if command == 'ingest':
        data = ingest_sources(root, only=args.only, force=args.force, dry_run=args.dry_run)
        return data, not any(data[k] for k in ['failed', 'unsupported', 'oversize', 'truncated', 'vanished'])
    if command == 'status':
        return compute_coverage(root), True
    if command == 'context':
        return build_context(root), True
    if command == 'check':
        data = check_files(root)
        return data, not data['errors']
    if command == 'query':
        return query_files(root, args.text, page_id=args.page, limit=args.limit), True
    if command == 'skip':
        return record_skip(root, args.key, args.raw_digest, args.reason), True
    if args.workflow_command == 'list':
        return workflows.inventory(root), True
    if args.workflow_command == 'search':
        return {'workflows': workflows.match(root, args.text, args.limit)}, True
    return workflows.load(root, args.id), True


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[0] if argv else ''
    machine = '--json' in argv
    try:
        args = build_parser().parse_args(argv)
        command = args.command + (' ' + args.workflow_command if args.command == 'workflow' else '')
        root = inside_root(Path.cwd().resolve(), args.root or '.', 'root', 'choose a root inside current workspace')
        if not root.is_dir():
            raise WikiError('E_PATH', 'root is not a directory', 'choose an existing directory', 2)
        data, ok = dispatch(args, root)
        envelope = {'ok': ok, 'command': command, 'data': data,
                    'error': None if ok else {'code': 'E_CONTENT', 'message': 'content anomalies found', 'next': 'inspect data'}}
        code = 0 if ok else 1
    except WikiError as error:
        envelope = {'ok': False, 'command': command, 'data': None, 'error': error.as_dict()}
        code = 2 if error.code in ('E_USAGE', 'E_PATH') else 1
    except (OSError, UnicodeError) as error:
        envelope = {'ok': False, 'command': command, 'data': None,
                    'error': {'code': 'E_IO', 'message': str(error), 'next': 'check file access and encoding'}}
        code = 1
    except KeyboardInterrupt:
        return 130
    print(json.dumps(envelope if machine else envelope, ensure_ascii=False, indent=None if machine else 2))
    return code
