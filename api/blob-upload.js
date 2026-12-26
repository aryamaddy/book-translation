const { issueSignedToken, presignUrl } = require('@vercel/blob');

module.exports = async function blobUpload(request, response) {
  response.setHeader('Cache-Control', 'private, no-store');
  if (request.method !== 'POST') return response.status(405).end();
  // Never forward session cookies to an origin supplied by the request.
  const origin = 'https://book-translation-sand.vercel.app';
  if (request.headers.origin !== origin || !request.headers['x-csrftoken']) {
    return response.status(403).json({ error: 'Refresh the dashboard before uploading.' });
  }
  try {
    const auth = await fetch(origin + '/api/upload-authorize/', {
      method: 'POST',
      headers: {
        cookie: request.headers.cookie || '',
        'content-type': 'application/json',
        'x-csrftoken': request.headers['x-csrftoken'],
        origin,
      },
      body: typeof request.body === 'string' ? request.body : JSON.stringify(request.body),
      redirect: 'manual',
    });
    if (!auth.headers.get('content-type')?.includes('application/json')) {
      return response.status(401).json({ error: 'Please sign in again before uploading.' });
    }
    const reservation = await auth.json();
    if (!auth.ok || reservation.book_url) return response.status(auth.status).json(reservation);
    const { pathname, size, expires } = reservation;
    const constraints = {
      pathname, maximumSizeInBytes: size, allowedContentTypes: ['application/pdf'],
      validUntil: expires,
    };
    const token = await issueSignedToken({ ...constraints, operations: ['put'] });
    const { presignedUrl } = await presignUrl(token, {
      ...constraints, operation: 'put', access: 'private', allowOverwrite: false,
    });
    return response.json({ pathname, url: presignedUrl });
  } catch {
    return response.status(503).json({ error: 'Upload authorization failed. Please retry.' });
  }
};
