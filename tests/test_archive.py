"""Imports a small made-up archive and reads it back, in the database and in the viewer."""
import fcntl, os, pathlib, pty, re, select, sqlite3, struct, subprocess, sys, tempfile, termios, time, unittest

HERE = pathlib.Path(__file__).resolve().parent.parent
CONFIG = '''
database = "index.db"
[time]
wall_clock = "America/New_York"
[me]
names = ["Sam Owner"]
[[source]]
format = "whatsapp"
path = "{copy}/{file}.txt"
'''
CHAT = '''3/4/19, 9:15 PM - Zebulon Quimby: did the parcel turn up in the end
3/4/19, 9:16 PM - Sam Owner: yes, this morning
two lines
3/4/19, 9:17 PM - Zebulon Quimby: ok
'''


class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = pathlib.Path(cls.tmp.name)
        (cls.root / 'archive.toml').write_text(CONFIG)
        (cls.root / 'people.tsv').write_text('Zebulon Quimby\twhatsapp:15551234567\n')
        for copy, text in (('phone', CHAT), ('backup', CHAT + '3/5/19, 8:00 AM - Zebulon Quimby: only in the backup\n')):
            (cls.root / copy).mkdir()
            (cls.root / copy / 'WhatsApp Zebulon Quimby +1 555-123-4567.txt').write_text(text)
        subprocess.run([sys.executable, '-m', 'chattimeline', 'import', cls.root], cwd=HERE, check=True, capture_output=True)
        cls.db = sqlite3.connect(cls.root / 'index.db')          # a relative database path is inside the archive

    @classmethod
    def tearDownClass(cls):
        cls.db.close(); cls.tmp.cleanup()

    def test_copies_merge(self):
        rows = self.db.execute('SELECT r.text, m.nsrc, m.dir FROM msgs m JOIN raw r ON r.id = m.rid ORDER BY m.ts').fetchall()
        self.assertEqual([(t, n) for t, n, _ in rows], [('did the parcel turn up in the end', 2), ('yes, this morning\ntwo lines', 2), ('ok', 2), ('only in the backup', 1)])
        self.assertEqual([d for *_, d in rows], ['in', 'out', 'in', 'in'])

    def test_wall_clock(self):
        self.assertEqual(self.db.execute('SELECT min(ts) FROM msgs').fetchone()[0], 1551752100)   # 9:15 PM in New York

    def view(self, *flags):
        """What the viewer paints: opened, then the sources window, then quit."""
        pid, fd = pty.fork()
        if not pid:
            os.chdir(HERE)
            os.execve(sys.executable, [sys.executable, '-m', 'chattimeline', 'view', str(self.root), *flags], {**os.environ, 'TERM': 'xterm-256color', 'LANG': 'C.UTF-8'})
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack('HHHH', 40, 160, 0, 0))
        out = b''
        for keys in (b'', b'\t', b'p', b' ', b'q'):
            os.write(fd, keys)
            end = time.time() + .6
            while time.time() < end:
                if select.select([fd], [], [], .1)[0]:
                    try: out += os.read(fd, 65536)
                    except OSError: break
        os.waitpid(pid, 0)
        return re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '', out.decode(errors='replace'))

    def test_viewer(self):
        page = self.view()
        for text in ('Zebulon Quimby', 'did the parcel turn up', 'source(s)', 'backup/WhatsApp'):
            self.assertIn(text, page)

    def test_demo_hides_names(self):
        page = self.view('--demo')
        self.assertIn('did the parcel turn up', page); self.assertIn('source(s)', page)
        for name in ('Zebulon', 'Quimby', '5551234567', 'Sam Owner', '555-123'):
            self.assertNotIn(name, page)


if __name__ == '__main__':
    unittest.main()
