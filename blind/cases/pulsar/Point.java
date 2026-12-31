// SPDX-License-Identifier: AGPL-3.0-only
/**
 * The point comes when all is set up and the test method is about to start. The run is over when the method is: to take
 * its servers and Java down would come on top of every future. The last line says how it ended.
 */
public class Point implements org.testng.IInvokedMethodListener {
    @Override
    public void beforeInvocation(org.testng.IInvokedMethod method, org.testng.ITestResult result) {
        if (!method.isTestMethod()) {
            return;
        }
        try {
            if (new ProcessBuilder("point").inheritIO().start().waitFor() != 0) {
                throw new IllegalStateException("no point");
            }
        } catch (java.io.IOException | InterruptedException error) {
            throw new IllegalStateException(error);
        }
    }

    @Override
    public void afterInvocation(org.testng.IInvokedMethod method, org.testng.ITestResult result) {
        if (!method.isTestMethod()) {
            return;
        }
        Throwable error = result.getThrowable();
        if (error == null && result.isSuccess()) {
            System.out.println("said: passed");
        } else {
            String where = "";
            if (error != null) {
                error.printStackTrace(System.out);
                for (StackTraceElement at : error.getStackTrace()) {
                    if (where.isEmpty() && at.getClassName().endsWith("ManagedCursorTest")) {
                        where = " at " + at.getFileName() + ":" + at.getLineNumber();
                    }
                }
            }
            System.out.println("said: " + String.valueOf(error).split("\n")[0] + where);
        }
        System.out.flush();
        Runtime.getRuntime().halt(error == null && result.isSuccess() ? 0 : 1);
    }
}
