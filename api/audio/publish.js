import crypto from 'node:crypto';
import { getDocument, setDocument } from '../../server/lib/firebaseRest.js';

const isAuthorized = (request) => {
  const secret = process.env.AUDIO_PUBLISH_SECRET || '';
  const authorization = request.headers.authorization || '';
  if (secret.length < 32 || !authorization.startsWith('Bearer ')) return false;
  const hash = (value) => crypto.createHash('sha256').update(value).digest();
  return crypto.timingSafeEqual(hash(authorization.slice(7)), hash(secret));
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
