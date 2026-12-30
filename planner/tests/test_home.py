from django.test import SimpleTestCase


class HomePageTests(SimpleTestCase):
    def test_home_page_introduces_the_api(self):
        response = self.client.get("/")
        self.assertContains(response, "Fuel route planner")
        self.assertContains(response, "http://testserver/api/route/")
        self.assertContains(response, "#readme")
        self.assertContains(response, "postman_collection.json")
