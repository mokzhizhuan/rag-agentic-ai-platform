const returnLink = document.getElementById('workspace-reset-return');
const requiredActionFinished = window.location.pathname.endsWith('/login-actions/required-action');

if (returnLink && requiredActionFinished) {
    window.location.replace(returnLink.href);
}
