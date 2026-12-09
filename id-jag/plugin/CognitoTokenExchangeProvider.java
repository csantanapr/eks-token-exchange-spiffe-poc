package idjag;

import java.util.Collections;
import java.util.List;

import com.yahoo.athenz.auth.TokenExchangeIdentityProvider;
import com.yahoo.athenz.auth.token.OAuth2Token;

/**
 * Teaches Athenz ZTS to accept an Amazon Cognito ID token as the subject token
 * of an ID-JAG exchange. ZTS has already verified the signature, issuer and
 * expiry (providers.json supplies Cognito's issuer and JWKS URL). This class
 * only maps the token to an Athenz principal.
 */
public class CognitoTokenExchangeProvider implements TokenExchangeIdentityProvider {

    /** Cognito user "alice" becomes the Athenz user principal user.alice. */
    @Override
    public String getTokenIdentity(OAuth2Token token) {
        Object username = token.getClaim("cognito:username");
        return username == null ? null : "user." + username;
    }

    /** The app client ID. ZTS compares it with the client ID registered for the calling service. */
    @Override
    public String getTokenAudience(OAuth2Token token) {
        Object aud = token.getClaim("aud");
        if (aud instanceof List && !((List<?>) aud).isEmpty()) {
            return ((List<?>) aud).get(0).toString();
        }
        return aud == null ? "" : aud.toString();
    }

    @Override
    public List<String> getTokenExchangeClaims() {
        return Collections.emptyList();
    }
}
