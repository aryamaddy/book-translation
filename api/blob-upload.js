const { handleUpload } = require('@vercel/blob/client');

module.exports = async function blobUpload(request, response) {
  if (request.method !== 'POST') {
    response.setHeader('Allow', 'POST');
    return response.status(405).json({ error: 'Method not allowed' });
  }
  const cookie = request.headers.cookie || '';
  const host = request.headers.host;
  if (!host || !/^[a-z0-9.-]+(?::\d+)?$/i.test(host)) {
    return response.status(400).json({ error: 'Invalid host' });
  }
  try {
    const authResponse = await fetch(`https://${host}/api/upload-authorize/`, {
      headers: { cookie },
      redirect: 'manual',
    });
    if (!authResponse.ok) return response.status(401).json({ error: 'Sign in again before uploading.' });
    const { user_id: userId } = await authResponse.json();
    const body = typeof request.body === 'string' ? JSON.parse(request.body) : request.body;
    const result = await handleUpload({
      body,
      request,
      onBeforeGenerateToken: async (pathname) => {
        if (typeof pathname !== 'string' || !pathname.startsWith(`books/${userId}/`) || !pathname.toLowerCase().endsWith('.pdf')) {
          throw new Error('Upload path is not allowed.');
        }
        return {
          allowedContentTypes: ['application/pdf'],
          maximumSizeInBytes: 100 * 1024 * 1024,
          addRandomSuffix: true,
          tokenPayload: JSON.stringify({ userId }),
        };
      },
    });
    return response.status(200).json(result);
  } catch (error) {
    console.error('Blob upload token request failed:', error.message);
    return response.status(400).json({ error: 'Could not authorize this upload.' });
  }
};
