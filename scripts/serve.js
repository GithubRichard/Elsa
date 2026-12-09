const http = require('http');
const fs = require('fs');
const path = require('path');

const root = path.join(__dirname, '..');
const server = http.createServer((req, res) => {
  const urlPath = (req.url || '/').split('?')[0];
  const filePath = path.join(root, urlPath === '/' ? 'princess_makeup_game.html' : urlPath);
  if (!filePath.startsWith(root) || !fs.existsSync(filePath)) {
    res.writeHead(404); res.end('Not found'); return;
  }
  const ext = path.extname(filePath);
  const mime = ext === '.html' ? 'text/html; charset=utf-8' : 'application/octet-stream';
  res.writeHead(200, { 'Content-Type': mime });
  fs.createReadStream(filePath).pipe(res);
});

server.listen(8765, '127.0.0.1', () => {
  console.log('Preview server listening on http://127.0.0.1:8765/princess_makeup_game.html');
});
