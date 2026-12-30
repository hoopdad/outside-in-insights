// Obtains the web container's managed-identity token for outside-in-api (used by auth_request).
// The token lives only in nginx shared memory: it is never logged, written to disk or sent to the browser.

const REFRESH_MARGIN_SECONDS = 300;
const EXPIRY_MARGIN_SECONDS = 30;

function readCachedToken() {
    const raw = ngx.shared.api_token.get('current');
    return raw ? JSON.parse(raw) : null;
}

async function requestToken() {
    const endpoint = process.env.IDENTITY_ENDPOINT;
    const header = process.env.IDENTITY_HEADER;
    if (!endpoint || !header) {
        throw new Error('managed identity endpoint is not available');
    }

    // ngx.fetch cannot resolve "localhost" without a DNS resolver.
    let url = endpoint.replace('//localhost', '//127.0.0.1')
        + '?api-version=2019-08-01&resource=' + encodeURIComponent(process.env.API_AUTH_RESOURCE);
    if (process.env.API_AUTH_CLIENT_ID) {
        url += '&client_id=' + encodeURIComponent(process.env.API_AUTH_CLIENT_ID);
    }

    const reply = await ngx.fetch(url, { headers: { 'X-IDENTITY-HEADER': header } });
    if (!reply.ok) {
        throw new Error('managed identity endpoint returned HTTP ' + reply.status);
    }
    const body = await reply.json();
    const expiresOn = Number(body.expires_on);
    if (!body.access_token || !expiresOn) {
        throw new Error('managed identity endpoint returned an unusable response');
    }
    return { value: body.access_token, expiresOn: expiresOn };
}

async function authorize(r) {
    if (!process.env.API_AUTH_RESOURCE) {
        r.headersOut['X-Api-Auth-State'] = 'disabled';
        r.return(204);
        return;
    }

    const now = Math.floor(Date.now() / 1000);
    let token = readCachedToken();
    if (!token || token.expiresOn - now <= REFRESH_MARGIN_SECONDS) {
        try {
            token = await requestToken();
            ngx.shared.api_token.set('current', JSON.stringify(token));
        } catch (e) {
            r.error('API token request failed: ' + e.message);
            if (!token || token.expiresOn - now <= EXPIRY_MARGIN_SECONDS) {
                r.return(503);
                return;
            }
        }
    }

    r.headersOut['X-Api-Authorization'] = 'Bearer ' + token.value;
    r.headersOut['X-Api-Auth-State'] = 'attached';
    r.return(204);
}

export default { authorize };
