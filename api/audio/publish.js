import crypto from 'node:crypto';
import { getDocument, setDocument } from '../../server/lib/firebaseRest.js';

// Impressao digital (SHA-256) da senha aleatoria de 256 bits do robo. A senha em si
// fica apenas no GitHub Actions. Para trocar: gere outra senha e atualize este valor.
const SECRET_SHA256 = '93bd57fc1cbc7c0171e990f10d15339bb82282d5157b2452fd3c0d7414a60bd3';

const isAuthorized = (request) => {
  const authorization = request.headers.authorization || '';
  if (!authorization.startsWith('Bearer ')) return false;
  const received = crypto.createHash('sha256').update(authorization.slice(7)).digest();
  return crypto.timingSafeEqual(received, Buffer.from(SECRET_SHA256, 'hex'));
};

const isValidDate = (date) => {
  const match = /^(\d{2})-(\d{2})-(\d{4})$/.exec(date);
  if (!match) return false;
  const [, day, month, year] = match.map(Number);
  const parsed = new Date(Date.UTC(year, month - 1, day));
  return parsed.getUTCDate() === day && parsed.getUTCMonth() === month - 1;
};

const isHttpsUrl = (value) => {
  try {
    return new URL(value).protocol === 'https:';
  } catch {
    return false;
  }
};

// Usado pelo robo do audio diario. GET diz se a data ja tem audio; POST cadastra.
// Nunca sobrescreve: um audio colocado a mao no painel sempre tem prioridade.
export default async function handler(request, response) {
  if (!['GET', 'POST'].includes(request.method)) {
    response.setHeader('Allow', 'GET, POST');
    return response.status(405).json({ error: 'Metodo nao permitido.' });
  }
  if (!isAuthorized(request)) return response.status(401).json({ error: 'Nao autorizado.' });

  try {
    const source = (request.method === 'GET' ? request.query : request.body) || {};
    const text = (key) => String(source[key] || '').trim();
    const date = text('date');
    if (!isValidDate(date)) return response.status(400).json({ error: 'Data invalida. Use DD-MM-AAAA.' });

    const existing = await getDocument('dailyAudios', date);
    const exists = Boolean(existing?.audioUrl);
    if (request.method === 'GET') return response.status(200).json({ date, exists });
    if (exists) return response.status(409).json({ error: 'Ja existe audio nesta data.' });

    const title = text('title');
    const audioUrl = text('audioUrl');
    if (!title || title.length > 120) return response.status(400).json({ error: 'Titulo invalido.' });
    if (!isHttpsUrl(audioUrl)) return response.status(400).json({ error: 'URL do audio invalida.' });

    await setDocument('dailyAudios', date, {
      date,
      title,
      subtitle: text('subtitle').slice(0, 120),
      description: text('description').slice(0, 500),
      audioUrl,
      createdAt: new Date()
    });
    return response.status(201).json({ date, audioUrl });
  } catch (error) {
    console.error('Daily audio publish error:', error);
    return response.status(500).json({ error: 'Nao foi possivel publicar o audio.' });
  }
}
